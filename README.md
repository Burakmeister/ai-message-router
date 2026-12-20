# AI Message Router (PoC)

[![CI](https://github.com/Burakmeister/ai-message-router/actions/workflows/ci.yml/badge.svg)](https://github.com/Burakmeister/ai-message-router/actions/workflows/ci.yml)

Mikroserwis, który przyjmuje wiadomość od pracownika, interpretuje ją lokalnym modelem językowym
i przekazuje e-mailem do właściwego działu. Decyzję podejmuje agent AI: sam wywołuje narzędzie
`send_email` (tool calling), a wysłana wiadomość ma nagłówek `Reply-To` ustawiony na nadawcę
zgłoszenia.

Całość działa lokalnie w kontenerach: API (Python, FastAPI, LangChain), Ollama i Mailpit.
Szczegóły techniczne: [`docs/SZCZEGOLY.md`](docs/SZCZEGOLY.md). Raport z pomiarów jakości:
[`eval/REPORT.md`](eval/REPORT.md).

## Szybki start

Wymagania: Docker z Compose v2, około 15 GB wolnego miejsca na dysku i co najmniej 8 GB pamięci
RAM dostępnej dla Dockera (sam model zajmuje ok. 5 GB).

```bash
git clone https://github.com/Burakmeister/ai-message-router.git
cd ai-message-router
docker compose up -d
```

Pierwsze uruchomienie pobiera obraz Ollamy (ok. 3,3 GB) i model `qwen2.5:7b` (ok. 4,7 GB), więc
trwa kilka minut. Polecenie wraca, gdy model jest załadowany do pamięci, a API gotowe do pracy.
Postęp pobierania: `docker compose logs -f ollama-init`. Na słabszym sprzęcie można użyć
lżejszego modelu: wpis `OLLAMA_MODEL=qwen2.5:3b` w pliku `.env` i ponowne `docker compose up -d`.

| Co | Adres |
|---|---|
| Dokumentacja API (Swagger) | http://localhost:8000/api/v1/docs |
| Endpoint | `POST http://localhost:8000/api/v1/messages` |
| Panel przechwyconej poczty (Mailpit) | http://localhost:8025 |
| Stan API i zależności | http://localhost:8000/api/v1/health/ready |

## Przykładowe zapytanie

```bash
curl -X POST http://localhost:8000/api/v1/messages \
  -H "Content-Type: application/json" \
  -d '{"email": "jan.nowak@example.com", "message": "Nie działa mi komputer"}'
```

```json
{
  "request_id": "6aa84a9c2f26416f93ee2394101045fe",
  "routed_to": "help-desk@example.com",
  "reason": "Proszę o pomoc z komputerem",
  "fallback_used": false,
  "processing_ms": 4544
}
```

W Mailpicie (http://localhost:8025) pojawia się wiadomość do `help-desk@example.com`, a w zakładce
„Headers” widać `Reply-To: jan.nowak@example.com`.

Na Windowsie wygodniej użyć Swaggera („Try it out” przy `POST /api/v1/messages`, gotowe przykłady)
albo Postmana (import adresu `http://localhost:8000/api/v1/openapi.json`), bo konsola może
zepsuć kodowanie polskich znaków w cURL.

## Jak to działa

```mermaid
flowchart LR
    K[Klient] -->|POST /api/v1/messages| A[api<br/>FastAPI + agent LangChain]
    A -->|rozmowa z modelem<br/>tool calling| O[ollama<br/>qwen2.5:7b]
    A -->|SMTP, port 1025| M[mailpit]
    M -->|panel WWW, port 8025| P[Przeglądarka]
```

1. API waliduje dane i zapisuje adres nadawcy oraz treść w kontekście zgłoszenia, którego model
   nie widzi.
2. Model wybiera dział i wywołuje narzędzie `send_email` z trzema argumentami: `to`, `subject`,
   `summary`.
3. Narzędzie dokłada z kontekstu `Reply-To` i oryginalną treść, po czym wysyła e-mail. Agent
   kończy pracę zaraz po wysyłce.
4. Gdy agent nie wyśle e-maila (błąd modelu, adres spoza listy, przekroczony czas), kod sam
   przekazuje zgłoszenie na `other@example.com` i zwraca `fallback_used: true`.

Model nie może zmienić `Reply-To`, treści wiadomości ani wysłać jej poza listę pięciu adresów,
a jedno zgłoszenie daje najwyżej jeden e-mail.

## Zasady przypisywania do działów

Treść zadania podaje adresy bez opisu zakresów, a część z nich się nakłada. Przyjęty podział
(pełny prompt: `api/app/agent/system_prompt.md`):

| Adres | Zakres |
|---|---|
| `kadry@example.com` | formalne sprawy zatrudnienia: urlopy, L4, umowy, wynagrodzenie, zaświadczenia, czas pracy |
| `human-resources@example.com` | ludzie i rozwój: rekrutacja, wdrożenie, szkolenia, benefity, oceny, konflikty |
| `help-desk@example.com` | coś nie działa u użytkownika: komputer, drukarka, hasło, poczta, internet |
| `it@example.com` | prośby do IT, które nie są awarią: dostępy, uprawnienia, zakup sprzętu, serwery, sieć |
| `other@example.com` | wszystko inne i zgłoszenia nierozpoznane |

## Decyzje architektoniczne

- **Python, FastAPI.** Dokumentacja OpenAPI powstaje z kodu pod wymaganym adresem
  `/api/v1/docs`, a dane wejściowe waliduje Pydantic.
- **LangChain 1.x, `create_agent`.** Gotowa pętla agenta z tool callingiem, kontekstem
  uruchomienia niewidocznym dla modelu i ogranicznikami.
- **Model `qwen2.5:7b` na CPU.** Wybrany pomiarem spośród czterech modeli: najwyższa trafność,
  licencja Apache 2.0 i ok. 5 s na zgłoszenie bez karty graficznej.
- **Mailpit zamiast MailHoga.** Aktywnie rozwijany, te same porty i REST API do automatycznego
  sprawdzania wiadomości.
- **Kontener `ollama-init`.** Jednorazowo pobiera model i ładuje go do pamięci. API startuje
  dopiero po nim, więc po `docker compose up -d` środowisko jest od razu gotowe.
- **Endpoint synchroniczny z kolejką w pamięci.** Klient dostaje decyzję w odpowiedzi. Naraz
  pracuje jeden agent, a pozostałe zgłoszenia czekają na swoją kolej, zamiast konkurować o model.
- **Przypięte wersje i logi bez danych osobowych.** Obrazy i zależności (`uv.lock`) mają stałe
  wersje. Log to jedna linia JSON na zgłoszenie, bez treści i adresu nadawcy.

## Testy

Wymagają narzędzia [uv](https://docs.astral.sh/uv/). Z katalogu `api`:

```bash
uv run pytest                                          # bez Dockera i modelu, ok. 1 s
uv run pytest -m e2e                                   # na działającym środowisku
uv run ruff check . && uv run mypy app tests           # jakość kodu
```

CI uruchamia kontrolę jakości, testy bez Dockera i budowanie obrazu API przy każdej zmianie.

## Pomiar jakości

Agent został zmierzony na 200 zgłoszeniach z oczekiwanymi działami, w tym przypadkach
granicznych, sprawach spoza działów i próbach prompt injection
([`eval/REPORT.md`](eval/REPORT.md)).

| Model | Trafione | Do ręcznej poprawki | Czas: mediana | Licencja |
|---|---|---|---|---|
| **`qwen2.5:7b`** (domyślny) | **90,0%** | **10,0%** | 5,4 s | Apache 2.0 |
| `qwen2.5:3b` | 76,4% | 23,6% | 5,9 s* | badawcza, niekomercyjna |
| `llama3.2:3b` | 71,4% | 28,6% | 9,4 s* | Llama 3.2 Community |

Trafność z części kontrolnej (140 zgłoszeń). \* Czas zmierzony we wcześniejszej wersji agenta,
która wywoływała model dwa razy.

## Ograniczenia

- **Trafność.** Ok. 1 na 10 zgłoszeń wymaga ręcznego przekazania dalej. Najczęściej mylone są
  sprawy, dla których nie ma działu na liście (budynek, finanse).
- **Prompt injection.** Treść zgłoszenia może wpłynąć na wybór działu (4 z 10 prób), ale nie na
  `Reply-To`, treść wiadomości ani liczbę wysłanych e-maili.
- **Przepustowość.** Na CPU ok. 650 zgłoszeń na godzinę, obsługiwanych po kolei. Przy 20
  zgłoszeniach naraz wszystkie trafiają do działów, ale ostatnie czeka na odpowiedź ok. 2 minuty.
  Bez kolejki w pamięci 14 z tych 20 trafiało na `other@` przez przekroczony czas
  ([raport, sekcja 5](eval/REPORT.md#5-krok-3-pętla-agenta)).
- **Zakres PoC.** Brak uwierzytelniania, limitów zapytań i trwałego zapisu zgłoszeń: zgłoszenia
  czekające w kolejce giną przy restarcie API.

## Dalsze kroki

1. **Decyzje biznesu** w sprawach spornych z raportu, np. adres dla spraw budynku i finansów.
   Według raportu obniżyłoby to odsetek ręcznych poprawek z 10% do ok. 6–7%.
2. **Trwała kolejka.** Odpowiedź 202 z identyfikatorem zgłoszenia, zadania w Redisie lub bazie
   danych, osobny proces roboczy z ponawianiem. Zgłoszenia przetrwałyby restart, a klient nie
   czekałby na model.
3. **Skalowanie.** Ollama na GPU albo kilka instancji modelu i `MAX_CONCURRENT_AGENTS` większe
   od 1.
4. **Weryfikacja przez człowieka** zgłoszeń, przy których model jest niepewny.
5. **Uwierzytelnianie i limity zapytań** przed udostępnieniem API poza sieć lokalną.
6. **Load balancer.** Kilka par API + Ollama za load balancerem (np. nginx albo Traefik)
   rozkłada ruch poziomo. Limit `MAX_CONCURRENT_AGENTS` działa w każdej instancji osobno, więc
   przepustowość rośnie z liczbą instancji. Bez trwałej kolejki (punkt 2) każda instancja nadal
   gubi swoje oczekujące zgłoszenia przy restarcie.
