# Szczegóły techniczne

Uzupełnienie [README](../README.md): przebieg zgłoszenia, agent i zabezpieczenia, konfiguracja,
struktura repozytorium, testy i diagnostyka.

## Przebieg zgłoszenia

```mermaid
sequenceDiagram
    participant K as Klient
    participant A as API (routing.py)
    participant G as Agent (LangChain)
    participant O as Ollama
    participant M as Mailpit

    K->>A: POST /api/v1/messages {email, message}
    A->>A: walidacja danych, nadanie request_id
    A->>A: oczekiwanie na wolne miejsce dla agenta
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
3. **Kolejka w pamięci.** Naraz pracuje najwyżej `MAX_CONCURRENT_AGENTS` agentów (domyślnie 1).
   Pozostałe zgłoszenia czekają, a limit czasu agenta liczy się dopiero od rozpoczęcia pracy.
4. **Decyzja modelu.** Model dostaje prompt systemowy z opisem działów oraz treść zgłoszenia
   i odpowiada wywołaniem narzędzia `send_email` z trzema argumentami: `to`, `subject`, `summary`.
5. **Wysyłka.** Narzędzie łączy decyzję modelu z danymi z kontekstu, składa wiadomość i wysyła ją
   przez SMTP do Mailpita. Po udanej wysyłce agent kończy pracę bez pytania modelu o końcową
   odpowiedź. Gdy model podał adres spoza listy, e-mail nie wychodzi i model dostaje drugą szansę.
6. **Zabezpieczenie.** Jeśli agent nie doprowadził do wysłania e-maila, kod sam wysyła zgłoszenie
   na `other@example.com`.
7. **Odpowiedź i log.** API zwraca wynik i zapisuje jedną linię logu.

## Agent i narzędzie

Agent powstaje raz, przy pierwszym zgłoszeniu, przez `create_agent` z LangChaina
(`api/app/agent/agent.py`). Składa się z modelu (`ChatOllama`, temperatura 0), promptu
systemowego, jednego narzędzia i ogranicznika liczby wywołań modelu (najwyżej 3 na zgłoszenie).

Narzędzie `send_email` ma dwa rodzaje danych wejściowych:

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
  niczego nie wysyła, także gdy model zwróci kilka wywołań naraz (blokada w `RequestContext`).

### Zabezpieczenie `other@example.com`

Żadne zgłoszenie nie powinno zginąć z powodu błędu modelu. Kod wysyła wiadomość na adres awaryjny
i zwraca `fallback_used: true`, gdy:

| Sytuacja | Wynik |
|---|---|
| model odpowiedział tekstem, bez wywołania narzędzia | e-mail na `other@`, odpowiedź 200 |
| model trzy razy podał adres spoza listy | e-mail na `other@`, odpowiedź 200 |
| Ollama nie odpowiada albo zwraca błąd | e-mail na `other@`, odpowiedź 200 |
| agent przekroczył limit czasu (60 s od rozpoczęcia pracy) | e-mail na `other@`, odpowiedź 200 |
| serwer poczty nie działa | odpowiedź 502, bo niczego nie da się dostarczyć |

## Konfiguracja

Ustawienia mają wartości domyślne w `api/app/config.py` i można je nadpisać zmiennymi
środowiskowymi kontenera `api`.

| Zmienna | Domyślnie | Znaczenie |
|---|---|---|
| `OLLAMA_MODEL` | `qwen2.5:7b` | model używany przez agenta |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | adres Ollamy |
| `SMTP_HOST`, `SMTP_PORT` | `mailpit`, `1025` | serwer poczty |
| `MAIL_FROM` | `router@example.com` | nadawca techniczny wiadomości |
| `AGENT_TIMEOUT_S` | `60` | limit czasu pracy agenta nad jednym zgłoszeniem |
| `MAX_CONCURRENT_AGENTS` | `1` | ilu agentów pracuje naraz, reszta zgłoszeń czeka |
| `AGENT_DEBUG` | `false` | tryb diagnostyczny, opis niżej |

Model zmienia się jedną zmienną `OLLAMA_MODEL`, którą czytają usługi `ollama-init` (pobranie
i załadowanie modelu) oraz `api`. Wystarczy wpisać ją do pliku `.env` w katalogu głównym, na
przykład `OLLAMA_MODEL=qwen2.5:3b`, i wykonać `docker compose up -d`. Model musi obsługiwać
tool calling.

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
      routing.py            obsługa zgłoszenia: limit agentów, zabezpieczenie, log
      system_prompt.md      prompt systemowy (zwykły tekst)
  tests/                    testy jednostkowe i integracyjne (bez Dockera i modelu)
    e2e/                    testy e2e na działającym środowisku
scripts/
  send_examples.py          przykładowe zgłoszenia do ręcznego sprawdzenia
docs/
  SZCZEGOLY.md              ten dokument
eval/
  REPORT.md                 raport z pomiarów: modele, prompt, pętla agenta, obciążenie
  dataset.jsonl             200 zgłoszeń z oczekiwanymi działami
  run_eval.py, report.py    pomiar przez API i Mailpit, obliczanie statystyk
  load_test.py              test szczytu ruchu: wiele zgłoszeń naraz
  prompts/                  warianty promptu użyte w pomiarach
  docker-compose.prompt.yml podstawienie wariantu promptu w kontenerze (tylko pomiary)
  results/                  surowe wyniki, jedno zgłoszenie na linię
```

Katalog `routes/` nie zna LangChaina, a `agent/` nie zna HTTP. Łączy je jedna funkcja:
`route_message` w `agent/routing.py`.

## Testy

Oba zestawy wymagają narzędzia [uv](https://docs.astral.sh/uv/) i uruchamia się je z katalogu
`api`.

**Jednostkowe i integracyjne** (`uv run pytest`) działają bez Dockera i bez modelu: zamiast
Ollamy używają atrapy, która zwraca przygotowane odpowiedzi, a zamiast SMTP skrzynki w pamięci.
Trwają około sekundy.

- Jednostkowe sprawdzają pojedyncze elementy: walidację danych wejściowych, składanie e-maila
  (nagłówki `To` i `Reply-To`, oczyszczanie tematu), endpointy health.
- Integracyjne łączą prawdziwego agenta LangChain, narzędzie `send_email` i obsługę zgłoszenia,
  a podmieniają tylko model i skrzynkę. Sprawdzają poprawienie błędnego adresu przez model,
  wysyłkę najwyżej jednego e-maila, kolejkowanie agentów i każdy scenariusz zabezpieczenia
  `other@`.

**E2e** (`uv run pytest -m e2e`) wysyłają zgłoszenia przez prawdziwe API do prawdziwego modelu
i sprawdzają wynik w Mailpicie. Wymagają wcześniejszego `docker compose up -d` i są domyślnie
pomijane. Pokrywają kryteria akceptacji: dokumentację pod `/api/v1/docs`, gotowość środowiska,
pojawienie się jednego e-maila po zapytaniu, odbiorcę z listy działów i nagłówek `Reply-To`.
Osobny test sprawdza, że odpowiedzi udzielił model, a nie zabezpieczenie `other@`. Dwa testy
z przykładami z treści zadania zależą od decyzji modelu, więc mogą zawieść po zmianie modelu albo
promptu.

**CI** (GitHub Actions) przy każdym pushu na `main` i każdym pull requeście uruchamia ruff, mypy,
testy bez Dockera i budowanie obrazu API. Testów e2e nie uruchamia: wymagałyby pobierania modelu
przy każdym przebiegu, a dwa z nich zależą od decyzji modelu.

## Pomiar jakości

Pełny raport: [`eval/REPORT.md`](../eval/REPORT.md). Pomiar powtarza się na działającym
środowisku:

```bash
python eval/run_eval.py --model qwen2.5:7b --label moj-pomiar
python eval/report.py --split test
```

Istniejący plik wyników jest wznawiany (zmierzone zgłoszenia są pomijane), dlatego nowy pomiar
potrzebuje własnej nazwy w `--label`.

Modele z trybem „myślenia” okazały się na CPU za wolne. Sprawdzony `qwen3:4b` przed wywołaniem
narzędzia generował kilkaset tokenów rozumowania (623 tokeny przy ok. 17 tokenach na sekundę,
czyli 35 s na jedno wywołanie modelu) i 114 ze 155 zmierzonych zgłoszeń przekroczyło limit
czasu. Wyłączenie myślenia parametrem `think: false` w Ollamie 0.40.25 nie pomogło, więc model
został wykluczony z porównania.

## Diagnostyka

Logi API, jedna linia JSON na zgłoszenie (`request_id`, dział, `fallback_used`, czas, długość
wiadomości, bez treści i adresu nadawcy):

```bash
docker compose logs -f api
```

Tryb diagnostyczny wypisuje każdy krok agenta: wiadomości wysłane do modelu, wywołanie narzędzia
z argumentami i wynik. Włącza się go wpisem `AGENT_DEBUG=true` w pliku `.env` w katalogu głównym
i poleceniem `docker compose up -d`. Tryb jest przeznaczony do pracy lokalnej, bo logi zawierają
wtedy pełną treść zgłoszeń.

Identyfikator `request_id` łączy trzy miejsca: odpowiedź API, linię logu i nagłówek
`X-Request-ID` wiadomości w Mailpicie.
