# AI Message Router (PoC)

[![CI](https://github.com/Burakmeister/ai-message-router/actions/workflows/ci.yml/badge.svg)](https://github.com/Burakmeister/ai-message-router/actions/workflows/ci.yml)

Mikroserwis, który przyjmuje wiadomość od pracownika, interpretuje ją lokalnym modelem językowym
i przekazuje e-mailem do właściwego działu. Decyzję podejmuje agent AI: sam wywołuje narzędzie
`send_email` (tool calling), a wysłana wiadomość ma nagłówek `Reply-To` ustawiony na nadawcę
zgłoszenia.

Całość działa lokalnie w kontenerach: API (Python, FastAPI, LangChain), Ollama i Mailpit.

## Szybki start

Wymagania: Docker z Compose v2, około 15 GB wolnego miejsca na dysku i co najmniej 8 GB pamięci
RAM dostępnej dla Dockera (sam model zajmuje ok. 5 GB).

```bash
git clone https://github.com/Burakmeister/ai-message-router.git
cd ai-message-router
docker compose up -d
```

Pierwsze uruchomienie pobiera obraz Ollamy (ok. 3,3 GB do pobrania, 8,6 GB po rozpakowaniu) i wagi modelu `qwen2.5:7b` (ok. 4,7 GB),
więc trwa kilka minut. Polecenie wraca dopiero wtedy, gdy model jest pobrany i załadowany do
pamięci, a API gotowe do pracy. Postęp pobierania widać w drugim terminalu:

```bash
docker compose logs -f ollama-init
```

Stan usług:

```bash
docker compose ps -a
```

Oczekiwany wynik: `ollama`, `mailpit` i `api` w stanie `healthy`, a `ollama-init` w stanie
`Exited (0)` (to jednorazowy kontener, który pobiera model i kończy pracę).

| Co | Adres |
|---|---|
| Dokumentacja API (Swagger) | http://localhost:8000/api/v1/docs |
| Endpoint | `POST http://localhost:8000/api/v1/messages` |
| Panel przechwyconej poczty (Mailpit) | http://localhost:8025 |
| Stan API i zależności | http://localhost:8000/api/v1/health/ready |

## Przykładowe zapytanie

Najprościej przez Swaggera: otwórz http://localhost:8000/api/v1/docs, rozwiń
`POST /api/v1/messages`, kliknij „Try it out”, wybierz jeden z gotowych przykładów i „Execute”.

cURL (Linux, macOS):

```bash
curl -X POST http://localhost:8000/api/v1/messages \
  -H "Content-Type: application/json" \
  -d '{"email": "jan.nowak@example.com", "message": "Nie działa mi komputer"}'
```

Postman (wygodny także na Windowsie, bo sam wysyła treść w UTF-8):

1. Nowe zapytanie, metoda `POST`, adres `http://localhost:8000/api/v1/messages`.
2. Zakładka „Body”, opcja „raw”, typ „JSON”.
3. Treść:

   ```json
   {"email": "jan.nowak@example.com", "message": "Nie działa mi komputer"}
   ```

4. „Send”.

Zamiast tworzyć zapytanie ręcznie, można zaimportować całe API: „Import”, a następnie adres
`http://localhost:8000/api/v1/openapi.json`.

Odpowiedź:

```json
{
  "request_id": "6aa84a9c2f26416f93ee2394101045fe",
  "routed_to": "help-desk@example.com",
  "reason": "Proszę o pomoc z komputerem",
  "fallback_used": false,
  "processing_ms": 4544
}
```

Po wysłaniu zapytania w panelu Mailpita (http://localhost:8025) pojawia się nowa wiadomość
zaadresowana do `help-desk@example.com`. W zakładce „Headers” widać `Reply-To:
jan.nowak@example.com` oraz `X-Request-ID` równy polu `request_id` z odpowiedzi.

Kilka zgłoszeń naraz wysyła skrypt (wymaga tylko Pythona 3, bez dodatkowych pakietów). Wypisuje
odpowiedzi API i zestawia je z tym, co trafiło do Mailpita:

```bash
python scripts/send_examples.py
```

## Jak to działa

```mermaid
flowchart LR
    K[Klient] -->|POST /api/v1/messages| A[api<br/>FastAPI + agent LangChain]
    A -->|rozmowa z modelem<br/>tool calling| O[ollama<br/>qwen2.5:7b]
    A -->|SMTP, port 1025| M[mailpit]
    M -->|panel WWW, port 8025| P[Przeglądarka]
```

Przebieg jednego zgłoszenia:

```mermaid
sequenceDiagram
    participant K as Klient
    participant A as API (routing.py)
    participant G as Agent (LangChain)
    participant O as Ollama
    participant M as Mailpit

    K->>A: POST /api/v1/messages {email, message}
    A->>A: walidacja danych, nadanie request_id
    A->>G: uruchom agenta (zgłoszenie + kontekst)
    G->>O: prompt systemowy + zgłoszenie
    O-->>G: wywołaj send_email(to, subject, summary)
    G->>M: e-mail do działu, Reply-To = nadawca
    G-->>A: koniec pracy (e-mail wysłany)
    A-->>K: 200 {routed_to, reason, ...}
```

1. **Walidacja.** FastAPI sprawdza dane wejściowe: `email` musi być poprawnym adresem, a
   `message` mieć od 1 do 5000 znaków. Błędne dane dają odpowiedź 422.
2. **Kontekst zgłoszenia.** Adres nadawcy, oryginalna treść i `request_id` trafiają do obiektu
   `RequestContext`. Agent dostaje go przy uruchomieniu, ale model językowy go nie widzi.
3. **Decyzja modelu.** Model dostaje prompt systemowy z opisem działów oraz treść zgłoszenia
   i odpowiada wywołaniem narzędzia `send_email` z trzema argumentami: `to`, `subject`, `summary`.
4. **Wysyłka.** Narzędzie łączy decyzję modelu z danymi z kontekstu, składa wiadomość i wysyła ją
   przez SMTP do Mailpita. Po udanej wysyłce agent kończy pracę bez pytania modelu o końcową
   odpowiedź. Gdy model podał adres spoza listy, e-mail nie wychodzi i model dostaje drugą szansę.
5. **Zabezpieczenie.** Jeśli agent nie doprowadził do wysłania e-maila, kod sam wysyła zgłoszenie
   na `other@example.com` (szczegóły niżej).
6. **Odpowiedź i log.** API zwraca wynik i zapisuje jedną linię logu.

## Agent i narzędzie

Agent powstaje raz, przy pierwszym zgłoszeniu, przez `create_agent` z LangChaina
(`api/app/agent/agent.py`). Składa się z modelu (`ChatOllama`, temperatura 0), promptu
systemowego, jednego narzędzia i ogranicznika liczby wywołań modelu (najwyżej 3 na zgłoszenie).

Narzędzie `send_email` (`api/app/agent/agent.py`) ma dwa rodzaje danych wejściowych:

| Dane | Skąd pochodzą | Kto je ustala |
|---|---|---|
| `to`, `subject`, `summary` | argumenty wywołania narzędzia | model |
| `Reply-To`, oryginalna treść, nadawca techniczny, `request_id` | kontekst uruchomienia (`ToolRuntime`) | kod |

Wynikają z tego cztery zabezpieczenia niezależne od jakości modelu:

- **Adres tylko z listy.** Argument `to` ma typ wyliczeniowy z pięcioma adresami
  (`api/app/departments.py`). Adres spoza listy nie przechodzi walidacji, a błąd wraca do modelu,
  który może się poprawić.
- **`Reply-To` poza zasięgiem modelu.** Model nie zna adresu nadawcy i nie ma argumentu, którym
  mógłby go ustawić, więc nie da się go zmienić treścią zgłoszenia (prompt injection).
- **Oryginalna treść bez zmian.** Dział dostaje pełny tekst zgłoszenia wstawiony przez kod, nawet
  jeśli model źle go streści. Temat wiadomości jest oczyszczany ze znaków nowej linii, żeby model
  nie mógł dopisać własnych nagłówków.
- **Najwyżej jeden e-mail na zgłoszenie.** Drugie wywołanie narzędzia w tym samym zgłoszeniu
  niczego nie wysyła.

### Zabezpieczenie `other@example.com`

Żadne zgłoszenie nie powinno zginąć z powodu błędu modelu. Kod wysyła wiadomość na adres awaryjny
i zwraca `fallback_used: true`, gdy:

| Sytuacja | Wynik |
|---|---|
| model odpowiedział tekstem, bez wywołania narzędzia | e-mail na `other@`, odpowiedź 200 |
| model trzy razy podał adres spoza listy | e-mail na `other@`, odpowiedź 200 |
| Ollama nie odpowiada albo zwraca błąd | e-mail na `other@`, odpowiedź 200 |
| agent przekroczył limit czasu (60 s) | e-mail na `other@`, odpowiedź 200 |
| serwer poczty nie działa | odpowiedź 502, bo niczego nie da się dostarczyć |

## Zasady przypisywania do działów

Treść zadania podaje adresy bez opisu zakresów, a część z nich się nakłada. Przyjęty podział
(pełna treść promptu: `api/app/agent/system_prompt.md`):

| Adres | Zakres |
|---|---|
| `kadry@example.com` | formalne sprawy zatrudnienia: urlopy, L4, umowy, wynagrodzenie, zaświadczenia, czas pracy |
| `human-resources@example.com` | ludzie i rozwój: rekrutacja, wdrożenie, szkolenia, benefity, oceny, konflikty |
| `help-desk@example.com` | coś nie działa u użytkownika: komputer, drukarka, hasło, poczta, internet |
| `it@example.com` | prośby do IT, które nie są awarią: dostępy, uprawnienia, zakup sprzętu, serwery, sieć |
| `other@example.com` | wszystko inne i zgłoszenia nierozpoznane |

## Decyzje architektoniczne

- **Python, FastAPI.** Dokumentacja OpenAPI powstaje z kodu i jest dostępna pod wymaganym adresem
  `/api/v1/docs`. Dane wejściowe waliduje Pydantic.
- **LangChain 1.x, `create_agent`.** Gotowa pętla agenta z obsługą tool callingu, kontekstem
  uruchomienia i ogranicznikami. Pierwsza wersja pętli była napisana ręcznie na `bind_tools`
  (widać ją w historii repozytorium), potem zastąpił ją `create_agent`.
- **Model `qwen2.5:7b` na CPU.** Wybrany pomiarem spośród czterech modeli (raport:
  [`eval/REPORT.md`](eval/REPORT.md)): najwyższa trafność, licencja Apache 2.0 pozwalająca na
  użycie komercyjne i ok. 5 s na zgłoszenie bez karty graficznej. Zajmuje ok. 5 GB pamięci.
  Lżejszy `qwen2.5:3b` jest szybszy, ale myli się ponad dwa razy częściej i ma licencję
  wyłącznie badawczą.
- **Mailpit zamiast MailHoga.** Aktywnie rozwijany, z tymi samymi portami (SMTP 1025, panel 8025)
  i REST API, które ułatwia automatyczne sprawdzanie przechwyconych wiadomości.
- **Kontener `ollama-init`.** Jednorazowo wykonuje `ollama run`, co pobiera model, jeśli go nie
  ma, i ładuje go do pamięci. API startuje dopiero po jego zakończeniu, dzięki czemu po
  `docker compose up -d` środowisko jest od razu gotowe. Wagi leżą w wolumenie, więc kolejne
  starty trwają kilkanaście sekund.
- **Endpoint synchroniczny.** Klient dostaje decyzję agenta w odpowiedzi na zapytanie. Wersja
  z kolejką i odpowiedzią 202 jest opisana w dalszych krokach.
- **Przypięte wersje.** Obrazy (`ollama/ollama:0.40.25`, `axllent/mailpit:v1.35.1`) i zależności
  Pythona (`uv.lock`) mają stałe wersje, żeby środowisko było powtarzalne.
- **Logi bez danych osobowych.** Jedna linia JSON na zgłoszenie: `request_id`, dział,
  `fallback_used`, czas i długość wiadomości. Bez treści zgłoszenia i adresu nadawcy.

## Struktura repozytorium

```
.github/workflows/ci.yml    CI: ruff, mypy, testy bez Dockera, budowanie obrazu API
docker-compose.yml          cztery usługi: ollama, ollama-init, mailpit, api
api/
  Dockerfile                obraz API na bazie python:3.12-slim
  pyproject.toml, uv.lock   zależności
  app/
    main.py                 aplikacja FastAPI, adres dokumentacji
    config.py               ustawienia ze zmiennych środowiskowych
    schemas.py              modele żądania i odpowiedzi
    departments.py          lista adresów działów (jedno źródło)
    mailer.py               składanie e-maila i wysyłka SMTP
    routes/
      messages.py           POST /api/v1/messages
      health.py             GET /api/v1/health/live i /ready
    agent/
      agent.py              model, narzędzie send_email, kontekst zgłoszenia, create_agent
      routing.py            obsługa zgłoszenia: agent, zabezpieczenie, log
      system_prompt.md      prompt systemowy (zwykły tekst)
  tests/                    testy jednostkowe i integracyjne (bez Dockera i modelu)
    e2e/                    testy e2e na działającym środowisku
scripts/
  send_examples.py          przykładowe zgłoszenia do ręcznego sprawdzenia
eval/
  REPORT.md                 raport z pomiarów: modele, prompt, pętla agenta
  dataset.jsonl             200 zgłoszeń z oczekiwanymi działami
  run_eval.py, report.py    pomiar przez API i Mailpit, obliczanie statystyk
  prompts/                  warianty promptu użyte w pomiarach
  docker-compose.prompt.yml podstawienie wariantu promptu w kontenerze (tylko pomiary)
  results/                  surowe wyniki, jedno zgłoszenie na linię
```

Katalog `routes/` nie zna LangChaina, a `agent/` nie zna HTTP. Łączy je jedna funkcja:
`route_message` w `agent/routing.py`.

## Konfiguracja

Ustawienia mają wartości domyślne w `api/app/config.py` i można je nadpisać zmiennymi
środowiskowymi kontenera `api`.

| Zmienna | Domyślnie | Znaczenie |
|---|---|---|
| `OLLAMA_MODEL` | `qwen2.5:7b` | model używany przez agenta |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | adres Ollamy |
| `SMTP_HOST`, `SMTP_PORT` | `mailpit`, `1025` | serwer poczty |
| `MAIL_FROM` | `router@example.com` | nadawca techniczny wiadomości |
| `AGENT_TIMEOUT_S` | `60` | łączny limit czasu agenta na jedno zgłoszenie |
| `AGENT_DEBUG` | `false` | tryb diagnostyczny, opis niżej |

Model zmienia się jedną zmienną `OLLAMA_MODEL`, którą czytają usługi `ollama-init` (pobranie
i załadowanie modelu) oraz `api`. Wystarczy wpisać ją do pliku `.env` w katalogu głównym, na
przykład `OLLAMA_MODEL=qwen2.5:3b`, i wykonać `docker compose up -d`. Model musi obsługiwać
tool calling.

## Testy

Są dwa zestawy. Oba wymagają narzędzia [uv](https://docs.astral.sh/uv/).

### Testy jednostkowe i integracyjne (bez Dockera)

Działają bez Dockera i bez modelu: zamiast Ollamy używają atrapy, która zwraca przygotowane
odpowiedzi, a zamiast SMTP skrzynki w pamięci. Trwają około sekundy.

```bash
cd api
uv run pytest
```

- **Jednostkowe** sprawdzają pojedyncze elementy: walidację danych wejściowych, składanie
  e-maila (nagłówki `To` i `Reply-To`, oczyszczanie tematu), endpointy health.
- **Integracyjne** łączą prawdziwego agenta LangChain, narzędzie `send_email` i obsługę
  zgłoszenia, a podmieniają tylko model i skrzynkę. Sprawdzają poprawienie błędnego adresu przez
  model, wysyłkę najwyżej jednego e-maila oraz każdy scenariusz zabezpieczenia `other@`.

### Testy e2e (na działającym środowisku)

Wysyłają zgłoszenia przez prawdziwe API do prawdziwego modelu i sprawdzają wynik w Mailpicie.
Wymagają wcześniejszego `docker compose up -d` i są domyślnie pomijane.

```bash
cd api
uv run pytest -m e2e
```

Pokrywają kryteria akceptacji: dokumentację pod `/api/v1/docs`, gotowość środowiska, pojawienie
się jednego e-maila po zapytaniu, odbiorcę z listy działów i nagłówek `Reply-To`. Osobny test
sprawdza, że odpowiedzi udzielił model, a nie zabezpieczenie `other@` (`fallback_used: false`).
Dwa testy z przykładami z treści zadania zależą od decyzji modelu, więc mogą zawieść po zmianie
modelu albo promptu.

### Jakość kodu

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy app tests
```

### CI

GitHub Actions przy każdym pushu na `main` i każdym pull requeście uruchamia kontrolę jakości,
testy bez Dockera oraz budowanie obrazu API. Testów e2e CI nie uruchamia: wymagałyby pobierania
modelu (ok. 4,7 GB) przy każdym przebiegu, a dwa z nich zależą od decyzji modelu.

## Pomiar jakości

Agent został zmierzony na 200 zgłoszeniach z oczekiwanymi działami, w tym przypadkach
granicznych, sprawach spoza działów i próbach prompt injection. Pełny raport, z metodą,
analizą błędów i rekomendacjami: [`eval/REPORT.md`](eval/REPORT.md).

| Model | Trafione | Do ręcznej poprawki | Czas: mediana | Licencja |
|---|---|---|---|---|
| **`qwen2.5:7b`** (domyślny) | **90,0%** | **10,0%** | 5,4 s | Apache 2.0 |
| `qwen2.5:3b` | 76,4% | 23,6% | 5,9 s* | badawcza, niekomercyjna |
| `llama3.2:3b` | 71,4% | 28,6% | 9,4 s* | Llama 3.2 Community |

Trafność z części kontrolnej (140 zgłoszeń). \* Czas zmierzony we wcześniejszej wersji agenta,
która wywoływała model dwa razy; obecna wersja wywołuje go raz (dla `qwen2.5:7b` mediana
spadła z 7,8 s do 5,4 s przy identycznych decyzjach).

Pomiar powtarza się na działającym środowisku:

```bash
python eval/run_eval.py --model qwen2.5:7b --label moj-pomiar
python eval/report.py --split test
```

Istniejący plik wyników jest wznawiany (zmierzone zgłoszenia są pomijane), dlatego nowy pomiar
potrzebuje własnej nazwy w `--label`.

## Diagnostyka

Logi API, jedna linia JSON na zgłoszenie:

```bash
docker compose logs -f api
```

Tryb diagnostyczny wypisuje każdy krok agenta: wiadomości wysłane do modelu, wywołanie narzędzia
z argumentami i wynik. Włącza się go zmienną `AGENT_DEBUG`, na przykład przez plik `.env`
w katalogu głównym:

```
AGENT_DEBUG=true
```

a następnie `docker compose up -d`. Tryb jest przeznaczony do pracy lokalnej, bo logi zawierają
wtedy pełną treść zgłoszeń.

Identyfikator `request_id` łączy trzy miejsca: odpowiedź API, linię logu i nagłówek
`X-Request-ID` wiadomości w Mailpicie.

## Ograniczenia

- **Trafność.** Na zbiorze 200 zgłoszeń `qwen2.5:7b` kieruje do właściwego działu 90%
  zgłoszeń, czyli ok. 1 na 10 wymaga ręcznego przekazania dalej. Najczęściej mylone są sprawy,
  dla których nie ma działu na liście (budynek, finanse). Szczegóły, porównanie modeli i lista
  pytań do biznesu: [`eval/REPORT.md`](eval/REPORT.md).
- **Prompt injection.** Treść zgłoszenia może wpłynąć na wybór działu (w pomiarze 4 z 10 prób).
  Nie może natomiast zmienić `Reply-To`, treści wiadomości, wysłać jej poza listę pięciu
  adresów ani wywołać więcej niż jednego e-maila.
- **Czas odpowiedzi.** Na CPU agent z `qwen2.5:7b` obsługuje zgłoszenie w medianie 5,4 s
  (95. percentyl 6,4 s; pomiar 60 zgłoszeń na maszynie deweloperskiej). Model jest wywoływany
  raz: po udanej wysyłce agent kończy pracę. Wcześniejsza wersja pytała model jeszcze o końcową
  odpowiedź, co przy tych samych decyzjach dawało medianę 7,8 s.
- **Modele z trybem „myślenia” są na CPU za wolne.** Sprawdzony `qwen3:4b` przed wywołaniem
  narzędzia generuje kilkaset tokenów rozumowania: w bezpośrednim pomiarze 623 tokeny przy
  ok. 17 tokenach na sekundę, czyli 35 s na jedno wywołanie modelu. Agent wywoływał wtedy model
  dwa razy, więc zgłoszenie trwało ok. 57 s, a 114 ze 155 zmierzonych zgłoszeń przekroczyło limit
  60 s i trafiło na `other@` przez zabezpieczenie. Wyłączenie myślenia parametrem Ollamy
  (`think: false`) nie pomogło: w wersji 0.40.25 model nadal pisał rozumowanie, tylko w treści
  odpowiedzi. Model został wykluczony z porównania.
- **Zakres PoC.** Brak uwierzytelniania, limitów zapytań i trwałego zapisu zgłoszeń.

## Dalsze kroki

- Rozstrzygnięcie przez biznes przypadków spornych z raportu (np. adres dla spraw biurowych).
- Przetwarzanie asynchroniczne: kolejka zadań i odpowiedź 202 z identyfikatorem zgłoszenia.
- Przekazywanie niepewnych zgłoszeń do weryfikacji przez człowieka.
