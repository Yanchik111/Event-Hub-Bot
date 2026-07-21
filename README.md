#EventHub — Telegram bot for organizing events

Telegram bot on aiogram 3 for creating and managing events: participant registration, private events via invitation link, mailing lists, exporting lists to Excel and the admin panel.

## Features

### User
- First-time registration
- Event creation (title, description, location, date, max. number of participants)
- Public and private events (private events only via invitation link)
- View a list of available events and sign up
- View your events (organized and those you are participating in)
- List of event participants
- Ability to leave an event

### Organizer
- Close/open registration
- Edit event information (notifying participants of changes)
- Send messages to all participants
- Delete an event
- Export the list of participants to Excel (.xlsx)
- Receive an invitation link to an event

### Administrator
- View statistics (users, events, entries)
- View all events with the option to delete
- Ban users
- View activity logs

## Tech Stack

- **Python 3** + **aiogram 3** — an asynchronous framework for Telegram Bots
- **SQLAlchemy (async)** — ORM for working with a database
- **SQLite** — database (easily switches to PostgreSQL via a connection string)
- **openpyxl** — Excel file generation
- **FSM (Finite State Machine)** — managing multi-step dialogs (creating/editing events, banning, sending)

## Installation and Launch

1. Clone the repository and navigate to the project folder

2. Create a virtual environment: python -m venv venv
3. Activate it:
- Windows: `venv\Scripts\activate`
- Linux/Mac: `source venv/bin/activate`

4. Install dependencies: pip install -r requirements.txt
5. Create a bot via [@BotFather](https://t.me/BotFather) and get Token

6. Enter the token in `bot.py` (variable `BOT_TOKEN`)

7. Enter your Telegram ID in `config.py` (variable `ADMIN_IDS`) to access the admin panel.

8. Run the bot: python bot.py
The first time you run the bot, the `eventhub.db` database will be created automatically.

## Project Structure
eventhub_bot/
├── bot.py # main logic and all handlers
├── config.py # settings (list of administrators)
├── requirements.txt # project dependencies
├── database/
│ ├── engine.py # database connection
│ └── models.py # table models (User, Event, EventParticipant, ActivityLog)
└── states/
└── states.py # FSM states for multi-step scenarios