# Agile2026

[![Deploy](https://github.com/liankf/Agile2026/actions/workflows/deploy.yml/badge.svg)](https://github.com/liankf/Agile2026/actions/workflows/deploy.yml)

The customer-facing app for **7-ELEVEN 友善食光**: browse a store's unsold fresh food before closing time, reserve it at a discount, then pay and pick it up in store.

**Live:** [https://agile.liankf.com](https://agile.liankf.com)

## Features

- **Storefront** — items near expiry at a discount, with price, expiry and remaining stock per store; switch stores and sort by price or discount from the home page
- **Category filter** — narrow the storefront to one food category; the choice lives in the URL and survives sorting, adding to the cart, switching store and theme
- **Cart** — add and adjust quantities, capped by the store's remaining stock; cart actions update the page in place without a full reload
- **Orders** — checkout issues an order with a QR code to present in store; pending orders can be cancelled, returning items to stock
- **Theming** — light and dark themes, remembered for the session
- **Progressive enhancement** — every action works without JavaScript; `static/no-reload.js` only removes the page reloads

## Tech Stack

| Layer      | Technology                                                    |
| ---------- | ------------------------------------------------------------- |
| Backend    | Python · [Flask](https://flask.palletsprojects.com) · Jinja2  |
| QR codes   | [Segno](https://segno.readthedocs.io) (inline SVG)            |
| Frontend   | Plain HTML, CSS and JavaScript — no framework, no build step  |
| Deployment | GitHub Actions over SSH to a `systemd` service                |

## Local Development

Requires Python 3.9+.

```bash
git clone https://github.com/liankf/Agile2026.git
cd Agile2026
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

The app is served at [http://127.0.0.1:5000](http://127.0.0.1:5000) with Flask's debug reloader enabled.

## Deployment

Every push to `main` is deployed automatically to **[agile.liankf.com](https://agile.liankf.com)** by the [Deploy workflow](.github/workflows/deploy.yml):

1. Connects to the production host over SSH as the `agile` user.
2. Resets the checkout at `~/agile` to `origin/main`.
3. Installs `requirements.txt` into the host's `.venv`.
4. Restarts the `agile` systemd service.

Orders and the cart are saved to `instance/orders.json` and `instance/cart.json` inside the checkout. `git reset --hard` leaves these untracked files alone, so they survive redeploys and restarts.

The host is expected to hold a checkout at `~/agile` with a virtualenv at `.venv` and a systemd unit named `agile`. Two repository secrets are required:

| Secret     | Purpose                           |
| ---------- | --------------------------------- |
| `SSH_HOST` | Address of the production host    |
| `SSH_KEY`  | Private key of the `agile` user   |

## Project Structure

```text
.
├── app.py                      # Routes and cart/order logic
├── data.py                     # Seed data (stores, items, stock) and in-memory state
├── requirements.txt
├── static/
│   ├── no-reload.js            # Swaps in server responses without a page reload
│   └── style.css
├── templates/
│   ├── base.html
│   ├── index.html              # Storefront
│   ├── cart.html
│   └── orders.html             # Order history and QR tickets
└── .github/
    └── workflows/
        └── deploy.yml
```

## Notes

- All data lives in process memory (`data.py`). Nothing is persisted, so stock, carts and orders reset whenever the service restarts — including on every deploy.
- The UI is written in Traditional Chinese (`zh-Hant`).
