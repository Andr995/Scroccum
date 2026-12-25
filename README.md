# 🍽️ Vivat parasitus, Deus eum benedicat!

![Vivat parasitus, Deus eum benedicat!](assets/scroccum.png)

Bot Telegram progettato per intercettare tutte le conferenze, i convegni, i seminari e i workshop dell'**Università degli Studi di Catania (UNICT)** e capire — leggendo pagine HTML, programmi allegati in **PDF** e (opzionalmente) **locandine JPG/PNG** — se c'è **cibo gratis da scroccare** all'inizio (*welcome coffee / colazione*), durante (*coffee break / light lunch / catering*) o alla fine (*rinfresco / buffet / aperitivo / brindisi*).

---

## 🗺️ La Rotta dello Scrocco (Priorità Geografica)

Il motore di ranking (`scroccum/ranking.py` + `scroccum/geo.py`) applica una scala ferrea:

1. 🏰 **Cittadella Universitaria** *(priorità massima)* — DMI, DFA, DSC, DIEEI, DICAR, DI3A, DSF, BIOMETEC, GF Ingrassia, CHIRMED, MEDCLIN, Scuola di Medicina, Torre Biologica, Policlinico.
2. ⬇️ **In discesa** — Scuola Superiore di Catania (Villa San Saverio), DEI (Corso Italia), DSBGA / Orto Botanico / Via Androne.
3. 🏛️ **Centro Storico** — Giurisprudenza (Villa Cerami / Purità), DSPS, DISFOR, Palazzo Centrale, Palazzo Sangiuliano.
4. ⛪ **Monastero dei Benedettini** *(confine ultimo)* — DISUM, Italstra, Piazza Dante / Auditorium De Carlo.
5. 🚫 **Ragusa e Siracusa (MAI)** — le SDS di Siracusa (`architettura.unict.it`) e Ragusa (`sdsragusa.unict.it`) sono escluse alla radice, e qualsiasi evento sul portale centrale o sull'Agenda d'Ateneo che si svolga a Ragusa, Ibla, Modica, Siracusa o Ortigia viene bloccato dal filtro geografico (con guardia intelligente anti-falso-positivo per i cognomi dei docenti, es. *Prof.ssa Ragusa* o *Prof. Modica*).

---

## ⚙️ Cosa fa in automatico

- **Controllo completo multi-sito (almeno 1 volta al giorno, default `07:00` Europe/Rome)**:
  - Portale centrale `www.unict.it` (`/it/news`)
  - `www.agenda.unict.it` (`/prossimi-eventi.htm` + homepage)
  - Tutti i **20 sottositi** di dipartimenti e scuole catanesi (`/it/eventi`, archivi mensili `/it/tuttiglieventi/YYYY-MM`, pagine seminari scoperte dinamicamente e pagine `/it/notizie` filtrate per conferenze/seminari)
  - Download ed estrazione testo dai **programmi in PDF** allegati (`pypdf`)
  - Lettura opzionale delle **locandine grafiche** tramite Gemini Vision (`GEMINI_API_KEY`)
- **Alert giornaliero nuovi scrocchi**: quando spunta una nuova conferenza con cibo `CONFERMATO` sulla rotta, avvisa il gruppo.
- **Liturgia settimanale — `SCROCCO DELLA SETTIMANA`** *(default ogni Lunedì alle `09:00`)*:
  - Invia nel gruppo l'illustrazione minimal `assets/scroccum.png` e il bollettino **`SCROCCO DELLA SETTIMANA`**, incoronando lo *Scrocco Supremo*, sostenendo tutto il programma orario intercettato e listando il calendario completo degli scrocchi della settimana da Cittadella fino ai Benedettini.

---

## 🚀 Deploy su Render.com (passo-passo)

Il progetto include già [`render.yaml`](render.yaml) (Render Blueprint) e rileva automaticamente `RENDER_EXTERNAL_URL` per registrare il **Webhook Telegram** su `https://<tuo-servizio>.onrender.com/telegram`.

### 1. Crea il bot su Telegram (`@BotFather`)
1. Scrivi a **[@BotFather](https://t.me/BotFather)** → `/newbot`.
2. Come **nome visualizzato** imposta:
   ```text
   Vivat parasitus, Deus eum benedicat!
   ```
3. Scegli uno username (es. `vivat_parasitus_unict_bot`) e copia il **`TELEGRAM_BOT_TOKEN`**.
4. *(Consigliato)* In `@BotFather` → `/setuserpic` → carica [`assets/scroccum.png`](assets/scroccum.png).

### 2. Pubblica su Render.com
1. Carica questa cartella su un repository GitHub/GitLab.
2. Su **[Render Dashboard](https://dashboard.render.com/)** clicca **New +** → **Blueprint** e seleziona il repository (oppure **New Web Service** con Build Command `pip install -r requirements.txt` e Start Command `python -m scroccum`).
3. Inserisci le variabili d'ambiente richieste:
   - `TELEGRAM_BOT_TOKEN`: il token di `@BotFather`
   - `TELEGRAM_CHAT_IDS`: l'ID del tuo gruppo Telegram (es. `-1001234567890`). *Trucco: puoi anche lasciare vuoto al primo avvio, aggiungere il bot al gruppo, digitare `/chatid` nel gruppo e poi incollare l'ID su Render!*
   - `ADMIN_IDS` *(opzionale)*: il tuo user ID Telegram personale
   - `GEMINI_API_KEY` *(opzionale)*: API key Google AI Studio per leggere anche le locandine solo-immagine
4. Attendi `Live`: il bot imposta da solo il webhook e fa subito il primo giro di scraping!

### 3. Nota importante per il piano **Free** di Render (Keep-Alive / Cron)
Sul piano **Free**, Render addormenta i Web Service dopo 15 minuti senza traffico HTTP. Quando qualcuno scrive un comando su Telegram il container si sveglia da solo via webhook, ma per garantire che lo scraping delle `07:00` e lo **`SCROCCO DELLA SETTIMANA`** del lunedì alle `09:00` scattino spaccati al minuto anche a container freddo hai due opzioni gratuite:

- **Opzione A (Consigliata — [cron-job.org](https://cron-job.org), gratis)**:
  1. **Scraping giornaliero** (ogni giorno alle `07:00` Europe/Rome):
     `GET https://<tuo-servizio>.onrender.com/cron/scrape?key=<CRON_SECRET>`
  2. **Scrocco della settimana** (ogni lunedì alle `09:00` Europe/Rome):
     `GET https://<tuo-servizio>.onrender.com/cron/weekly?key=<CRON_SECRET>`
- **Opzione B (UptimeRobot)**: ping `GET https://<tuo-servizio>.onrender.com/health` ogni 10 minuti così la `JobQueue` interna resta sempre sveglia.

*(Il valore di `CRON_SECRET` lo trovi nella scheda **Environment** del servizio su Render).*

---

## 💻 Sviluppo e Test in Locale

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt pytest

# Test dello scraper live sui siti UNICT (senza bisogno di token Telegram!)
.\.venv\Scripts\python -m scroccum.cli scrape

# Rigenera l'illustrazione minimal PNG
.\.venv\Scripts\python -m scroccum.mascot

# Esegui la suite di unit test
.\.venv\Scripts\python -m pytest -q

# Avvia il bot in locale in long-polling (dopo aver copiato .env.example in .env)
.\.venv\Scripts\python -m scroccum
```

---

## 🤖 Comandi Telegram

| Comando | Descrizione |
| :--- | :--- |
| `/start`, `/help` | Presentazione con immagine minimal e guida della Rotta dello Scrocco |
| `/scrocchi` | Classifica dei migliori scrocchi in arrivo (Cittadella → Benedettini) |
| `/settimana` | Anteprima immediata di **SCROCCO DELLA SETTIMANA** + immagine |
| `/oggi` | Scrocchi (anche incerti) previsti oggi e domani |
| `/tutti` | Tutte le conferenze sulla rotta, anche quelle a secco |
| `/fonti` | Stato in tempo reale dei 22 portali/sottositi monitorati (+ 2 esclusi RG/SR) |
| `/aggiorna` | Forza un nuovo giro di scraping di tutti i dipartimenti |
| `/pubblica` | *(Admin)* Pubblica subito lo **SCROCCO DELLA SETTIMANA** nel gruppo |
| `/iscrivi` / `/disiscrivi` | *(Admin)* Attiva o disattiva i post automatici nella chat corrente |
| `/chatid` | Mostra l'ID numerico della chat da salvare in `TELEGRAM_CHAT_IDS` |
