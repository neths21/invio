# AI Inventory Tracker

A sophisticated inventory management system with AI-powered notifications and analysis.

## Features

- Complete inventory management with CRUD operations for products, categories, suppliers
- AI-generated notifications for low stock and irregular inventory activity
- AI analysis of inventory trends and purchase orders
- Automatic reorder suggestions when stock is low
- Machine Learning (ML) analytics for inventory optimization, including:
  - Popularity index calculation
  - Predicted days until reorder
  - AI-generated summaries for inventory insights
- Beautiful and professional user interface
- Authentication system with role-based access

## Technology Stack

- **Backend**: Flask (Python)
- **Database**: NeonDB (PostgreSQL)
- **AI Integration**: Google Gemini API
- **Frontend**: Bootstrap 5, Chart.js, DataTables
- **Authentication**: Flask-Login

## Setup Instructions

Requires Python 3.10+ and a PostgreSQL database (a free [Neon](https://neon.tech) project works).

1. Clone the repository and enter it:
   ```
   git clone <your-repo-url>
   cd invio
   ```

2. Create and activate a virtual environment:
   - Windows: `python -m venv venv` then `venv\Scripts\activate`
   - macOS/Linux: `python -m venv venv` then `source venv/bin/activate`

3. Install dependencies:
   ```
   pip install -r requirements.txt
   ```

4. Create a `.env` file in the project root:
   ```
   SECRET_KEY=change-me-to-a-long-random-string
   DATABASE_URL=postgresql://user:password@host/dbname?sslmode=require
   GEMINI_API_KEY=your_gemini_api_key
   MAIL_SERVER=smtp.yourmailserver.com
   MAIL_USERNAME=your_email@example.com
   MAIL_PASSWORD=your_email_password
   ```
   - `SECRET_KEY`, `DATABASE_URL`, `MAIL_SERVER`, `MAIL_USERNAME` and `MAIL_PASSWORD` are required; the app exits at startup without them.
   - `GEMINI_API_KEY` is optional but enables the chatbot, AI notifications and AI summaries. Get a free key at https://aistudio.google.com. Without it, the AI assistant shows a "not configured" message and analytics uses rule-based summaries.
   - `GEMINI_MODEL` (optional) overrides the model; the default is `gemini-flash-lite-latest`.
   - Real `MAIL_*` settings are only needed for the "email analytics report" feature. Placeholder values are fine otherwise.
   - Never commit `.env` (it is already in `.gitignore`).

5. Create the tables and load sample data (run once, on an empty database):
   ```
   python -m app.utils.sample_data
   ```
   The app creates missing tables on startup; this step adds the demo users, suppliers, categories and products.

6. Run the application:
   ```
   python run.py
   ```

7. Open http://localhost:5000

## Deploying (Vercel)

`vercel.json` is already configured. Set the same variables from step 4 in the Vercel project's Environment Variables, then deploy. Vercel imports `app` from `run.py` and does not use the local dev server.

## Troubleshooting

- **`password authentication failed`**: the password in `DATABASE_URL` is out of date; copy a fresh connection string from the Neon console.
- **`ERROR: Missing required env vars`**: one of the five required variables is missing from `.env`.
- **AI features say "not configured"**: set `GEMINI_API_KEY`. If you get a 404 from Google, set `GEMINI_MODEL` to a model your key supports.

## Logins

There are no default passwords. `python -m app.utils.sample_data` creates `admin` and `user` accounts with
random passwords that it prints once (or set `SAMPLE_ADMIN_PASSWORD` / `SAMPLE_USER_PASSWORD` before running it).
To set or rotate a password later:

```
python -m app.utils.reset_password admin
```

It asks for the new password without showing it. Rotate or delete the sample accounts before deploying.

## License

This project is licensed under the MIT License - see the LICENSE file for details.
