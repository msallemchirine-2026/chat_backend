# Rapport de mise à niveau asynchrone (`docs/async-upgrade-report.md`)

## 1. Endpoints mis à jour et ajoutés

### Endpoint mis à jour : `POST /chat`
* **Conversion en `async def` :** la route `chat_placeholder` utilise `async def` car elle délègue le traitement à une coroutine (`generate_chat_reply`) attendue avec `await`.
* **Service IA asynchrone :** `generate_chat_reply(message)` est une fonction `async def` (simulée avec `await asyncio.sleep(...)` ou branchée sur un client HTTP/IA asynchrone). Appeler cette fonction avec `await` garantit que FastAPI reçoit la chaîne de caractères finale (`str`) et non un objet coroutine non exécuté.
* **Timeout et gestion d'erreurs :** l'appel est entouré de `asyncio.wait_for(..., timeout=5.0)` et d'un bloc `try / except` qui renvoie :
  * `504 Gateway Timeout` en cas de `asyncio.TimeoutError` ;
  * `502 Bad Gateway` en cas de défaillance temporaire du service IA (`AIServiceError`) ;
  * `500 Internal Server Error` pour toute erreur inattendue.

### Nouvel endpoint concurrent : `POST /study-pack`
* Génère trois résultats indépendants (`cv`, `quiz`, `flashcards`) en parallèle via `asyncio.gather(generate_cv(...), generate_quiz(...), generate_flashcards(...))` sous un `asyncio.wait_for(..., timeout=5.0)` avec gestion d'erreurs (`504`, `502`, `500`).

---

## 2. Flux d'exécution asynchrone

1. Une requête HTTP arrive sur l'endpoint FastAPI (`async def`).
2. FastAPI planifie la coroutine sur la boucle d'événements (`event loop`) sans bloquer l'ensemble du processus pendant l'attente d'E/S.
3. Lorsqu'une opération lente rencontre `await` (`asyncio.sleep` ou un appel réseau asynchrone), le contrôle revient temporairement à la boucle d'événements pour traiter d'autres requêtes ou coroutines actives.
4. `asyncio.wait_for` surveille la durée d'exécution : si le délai est dépassé, la tâche est annulée et `asyncio.TimeoutError` est levée.
5. Une fois les résultats résolus, la route construit et retourne le modèle Pydantic (`ChatResponse` ou `StudyPackResponse`).

---

## 3. Séquentiel vs concurrent (`asyncio.gather`)

| Critère | Approche séquentielle (`await` un par un) | Approche concurrente (`asyncio.gather`) |
| :--- | :--- | :--- |
| **Ordre d'exécution** | Tâche 1, puis Tâche 2, puis Tâche 3 | Tâches 1, 2 et 3 lancées ensemble dans la boucle d'événements |
| **Durée totale (3 tâches de 1,5 s)** | ~4,5 secondes (`1,5 + 1,5 + 1,5`) | ~1,5 seconde (durée de la tâche la plus lente) |
| **Cas d'usage adapté** | Quand la tâche suivante dépend du résultat de la précédente | Quand les tâches sont indépendantes (ex. CV, quiz et flashcards) |

---

## 4. Test de timeout

### Scénario de test
1. Dans le service asynchrone (par exemple `generate_chat_reply` ou l'une des tâches de `/study-pack`), fixer temporairement le délai de simulation au-dessus du `timeout` configuré (ex. `await asyncio.sleep(6.0)` avec `timeout=2.0`).
2. Envoyer une requête `POST /chat` ou `POST /study-pack` (via `/docs`, `curl` ou `pytest` avec `httpx.AsyncClient`).

### Résultat attendu
* La requête échoue après environ **2,0 secondes** (et non 6,0 secondes).
* L'API répond avec le code HTTP **`504`** et le message d'erreur défini dans `HTTPException`.
* Remettre ensuite le délai normal de test et la valeur `timeout` souhaitée.

---

## 5. Quand l'asynchrone est utile (et quand il ne l'est pas)

* **Utile (opérations I/O-bound) :** appels à des API externes (OpenRouter, LLM, services tiers), requêtes HTTP asynchrones, accès réseau ou opérations d'entrée/sortie qui passent du temps à attendre une réponse externe.
* **Moins adapté ou à manier avec précaution (opérations CPU-bound) :** calculs lourds prolongés sur le processeur (qui bloquent la boucle d'événements s'ils tournent directement dedans sans worker/thread/processus dédié) ou endpoints purement synchrones sans `await`.