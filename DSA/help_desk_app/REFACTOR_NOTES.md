# Refactor notes (Week 3, Lab 1)

**The messy module:** the Week 2 `main.py` (CLI) and `async_intake.py`. To see the original code:
`git show 593f754:./main.py` and `git show 593f754:./async_intake.py` (run from this folder).

## What was wrong

* Each CLI function read input, ran SQL, applied business rules and printed the result.
* The "insert ticket + audit event" SQL existed twice, in `main.py` and `async_intake.py`.
* The database address and password were hardcoded in `async_intake.py` and imported by `main.py` and the tests.
* The three channels were wired by name in two places, with a `fail_phone` flag that only worked for phone.
* Rules could only be tested through a live, seeded database.

## Changes

| # | Before | After | Principle | Why it matters |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `resolve_ticket()` did input, SQL, rules and `print` | Router or CLI handles I/O, `TicketService` holds rules, repositories hold SQL | Single Responsibility | A change to the output format can't break a business rule |
| 2 | SQL strings inline in the CLI | `ticket_repo`, `event_repo`, `user_repo`, `token_repo` | Single Responsibility, repository pattern | Each query has one home |
| 3 | Ticket creation SQL duplicated for CLI and intake | Both call `TicketService.create_ticket` | DRY | The ticket and its audit event can't drift apart |
| 4 | Functions built queries directly on a pool, so tests needed Postgres | Services receive the pool and repositories as constructor arguments | Dependency Inversion | Unit tests pass in-memory fakes (`tests/fakes.py`) |
| 5 | `DB_DSN` constant with the password in code | `Settings` read from environment variables | Dependency Inversion, configuration outside code | Same code runs on the host, in Docker and in tests |
| 6 | `fetch_email_tickets`, `fetch_chat_tickets`, `fetch_phone_tickets` listed by name | `EmailChannel`, `ChatChannel`, `PhoneChannel` behind the `ChannelFetcher` protocol | Open/Closed, strategy pattern | A new channel is a new class plus one line in `build_fetchers()` |
| 7 | `run_concurrent(fail_phone=...)` | `run_concurrent(fail_channels={...})`, every channel treated the same | Liskov Substitution, Open/Closed | `IntakeService` never asks which channel it has |
| 8 | Channel list built inside the run functions | `build_fetchers()` factory, overridable in the constructor | Factory pattern | Tests can supply their own channels |
| 9 | Errors were `print` statements next to the SQL | Services raise domain errors; the CLI prints them, the API maps them to status codes | Single Responsibility | Two front ends share one set of rules |
| 10 | No notion of who is acting | Ticket reads and changes take a `CurrentUser`; ownership is checked in the service | Single Responsibility (one place for authorization) | A new endpoint gets the check by calling the service |

Interface Segregation shows up only in a small way: `ChannelFetcher` asks for a `name` and a `fetch` method and nothing else.

## What stayed the same

* The SQL for tickets and events moved with the same behaviour.
* Ticket changes and their audit events still commit in one transaction.
* Intake still uses `asyncio.gather(..., return_exceptions=True)` and a semaphore of 5.

## Still imperfect

* Repositories are plain modules passed as defaults. There is no declared interface, so a fake that returns the
  wrong type is not caught. This happened once: signup worked with fakes (dicts) and returned a 500 with real
  Postgres records. The integration tests now cover that path.
* `ChannelFetcher.fetch(fail=...)` puts a testing switch in the production interface.
* `TicketService` imports `CurrentUser` from `auth_service`; it would sit better in its own module.
