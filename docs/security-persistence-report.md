# Rapport de sécurité et de persistance — Backend de messagerie IA

## 1. Schéma de la base de données (`chat_app.db`)

La persistance repose sur SQLite et SQLAlchemy (`Base`, `SessionLocal`, `get_db`) avec trois tables liées par clés étrangères et suppression en cascade (`ondelete="CASCADE"`, `cascade="all, delete-orphan"`):

- **`users`**:
  - `id` (`Integer`, clé primaire, indexée)
  - `email` (`String(255)`, unique, indexée, non nul)
  - `password_hash` (`String(255)`, non nul)
  - `created_at` (`DateTime` UTC, non nul)
  - Relation `conversations` (`1 -> N` vers `Conversation`)
- **`conversations`**:
  - `id` (`Integer`, clé primaire, indexée)
  - `user_id` (`Integer`, clé étrangère vers `users.id`, indexée, non nul)
  - `title` (`String(255)`, défaut `"Nouvelle conversation"`, non nul)
  - `created_at` (`DateTime` UTC, non nul)
  - `updated_at` (`DateTime` UTC, non nul)
  - Relations `user` (`N -> 1` vers `User`) et `messages` (`1 -> N` vers `Message`, triée par `Message.id`)
- **`messages`**:
  - `id` (`Integer`, clé primaire, indexée)
  - `conversation_id` (`Integer`, clé étrangère vers `conversations.id`, indexée, non nul)
  - `role` (`String(32)`, non nul — `"user"` ou `"assistant"`)
  - `content` (`Text`, non nul)
  - `tokens_used` (`Integer`, défaut `0`, non nul)
  - `created_at` (`DateTime` UTC, non nul)
  - Relation `conversation` (`N -> 1` vers `Conversation`)

---

## 2. Flux d'authentification

1. **Inscription (`POST /register`)**:
   - L'e-mail est normalisé (`strip().lower()`).
   - Le mot de passe est validé par Pydantic (`min_length=8`, `max_length=128`) puis haché via `pwdlib` (`PasswordHash.recommended()` / Argon2) avant insertion.
   - Un doublon d'e-mail retourne `409 Conflict`.
2. **Connexion (`POST /login`)**:
   - Vérification de l'utilisateur et comparaison du mot de passe en clair avec `password_hash` via `verify_password`.
   - En cas de succès, génération d'un jeton JWT signé (`HS256`) contenant `sub` (`str(user_id)`), `email` et `exp` (`ACCESS_TOKEN_EXPIRE_MINUTES`).
3. **Accès aux routes protégées (`get_current_user`)**:
   - Extraction du jeton via `HTTPBearer` (`Authorization: Bearer <token>`).
   - Décodage et validation de la signature et de l'expiration (`jwt.decode`), puis récupération de l'`User` en base.
   - Tout jeton manquant, mal formé, expiré ou lié à un utilisateur inexistant retourne `401 Unauthorized`.

---

## 3. Règle de propriété (isolation des données privées)

- La liste des conversations (`GET /conversations`) filtre strictement par `Conversation.user_id == current_user.id`.
- L'accès à une conversation précise (`GET /conversations/{conversation_id}`) et l'ajout de messages (`POST /conversations/{conversation_id}/messages`) passent par `get_owned_conversation`:
  1. Si la conversation n'existe pas -> `404 Not Found`.
  2. Si `conversation.user_id != current_user.id` -> `403 Forbidden`.
  3. Sinon, l'opération est autorisée et l'échange (`user` + `assistant`) est enregistré en base de données dans une même transaction (`db.commit()`).

---

## 4. Test prouvant la protection des données privées

Le test automatisé suivant (avec `pytest` et `TestClient`) vérifie que l'utilisateur B ne peut ni lire ni écrire dans la conversation créée par l'utilisateur A :

```python
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app

SQLALCHEMY_TEST_DATABASE_URL = "sqlite:///./test_private_data.db"
engine = create_engine(
    SQLALCHEMY_TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)


def test_user_b_cannot_read_or_write_user_a_conversation():
    # 1. Création et connexion de l'utilisateur A
    res_reg_a = client.post(
        "/register",
        json={"email": "user_a@example.com", "password": "Password123!"},
    )
    assert res_reg_a.status_code == 201
    token_a = client.post(
        "/login",
        json={"email": "user_a@example.com", "password": "Password123!"},
    ).json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 2. L'utilisateur A crée une conversation privée
    res_conv = client.post(
        "/conversations",
        json={"title": "Notes privées de A"},
        headers=headers_a,
    )
    assert res_conv.status_code == 201
    conv_id = res_conv.json()["id"]

    # 3. Création et connexion de l'utilisateur B
    res_reg_b = client.post(
        "/register",
        json={"email": "user_b@example.com", "password": "Password123!"},
    )
    assert res_reg_b.status_code == 201
    token_b = client.post(
        "/login",
        json={"email": "user_b@example.com", "password": "Password123!"},
    ).json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 4. L'utilisateur B ne voit pas la conversation de A dans sa liste
    list_b = client.get("/conversations", headers=headers_b)
    assert list_b.status_code == 200
    assert all(c["id"] != conv_id for c in list_b.json())

    # 5. L'utilisateur B ne peut pas lire la conversation de A (403 Forbidden)
    read_forbidden = client.get(f"/conversations/{conv_id}", headers=headers_b)
    assert read_forbidden.status_code == 403

    # 6. L'utilisateur B ne peut pas envoyer de message dans la conversation de A (403 Forbidden)
    write_forbidden = client.post(
        f"/conversations/{conv_id}/messages",
        json={"content": "Tentative d'écriture non autorisée"},
        headers=headers_b,
    )
    assert write_forbidden.status_code == 403