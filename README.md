# Agile2026

[![Deploy](https://github.com/liankf/Agile2026/actions/workflows/deploy.yml/badge.svg)](https://github.com/liankf/Agile2026/actions/workflows/deploy.yml)

The customer-facing app for **7-ELEVEN 友善食光**: browse a store's unsold fresh food before closing time, reserve it at a discount, then pay and pick it up in store.

**Live:** [https://agile.liankf.com](https://agile.liankf.com)

## Features

- **Storefront** — items near expiry at a discount, with price, expiry and remaining stock per store; switch stores and sort by price or discount from the home page
- **Category filter** — narrow the storefront to one food category; the choice lives in the URL and survives sorting, adding to the cart, switching store and theme
- **Demo users** — switch between two users from the header. Each user has a separate cart and order history, with shared store inventory.
- **Cart** — each line shows the remaining quantity. The storefront and cart refresh automatically while visible. If inventory falls below the selected quantity, reduce it or remove the line. Remove expired or unlisted items before checkout.
- **Orders** — checkout validates the entire cart against current inventory and saves the order, stock changes, and cleared cart together. A failed checkout preserves the cart. Pending orders can be cancelled before the final 30 minutes of their pickup window, returning items to stock. The QR code opens a demo pickup confirmation page. Cancelled, collected, and expired orders cannot be redeemed.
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

Orders, carts and shared inventory are saved to `instance/reservation-state.json` inside the checkout. `git reset --hard` leaves this untracked file in place. If the state file does not exist, the app reads the legacy `instance/orders.json` and `instance/cart.json` as user 1's data and includes them in its first write.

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

- Demo inventory keeps its original batch date after saving so item deadlines stay fixed across requests and restarts.
- The UI is written in Traditional Chinese (`zh-Hant`).
