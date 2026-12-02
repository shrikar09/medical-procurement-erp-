# Medical Procurement ERP

A Python web app for hospital purchasing and distributor fulfilment. This independent implementation uses Flask, Jinja and SQLite. All demo data describes fictional accounts and products.

| Role | Workflow |
| --- | --- |
| Hospital | Browse catalogue, order available stock and track own orders |
| Distributor | Add products, restock own items and dispatch or deliver orders |
| Admin | Review catalogue and orders across accounts |

## Project overview

Hospitals need to know what supplies are available, how much an order will cost and whether it has been dispatched. Distributors need to keep stock counts accurate as orders come in. This project connects those workflows in a shared web app with a separate view for each role.

### Example order

1. A distributor lists boxes of gloves at £8.50 each with 60 boxes in stock.
2. A hospital orders 12 boxes. The app records an order for £102.00 at the purchase price and reduces stock to 48 boxes in the same database transaction.
3. The distributor moves the order from **Placed** to **Dispatched** to **Delivered**. The hospital can see the status on its dashboard, and the admin can review orders across accounts.

### How the application fits together

| Layer | Responsibility |
| --- | --- |
| Jinja and HTML | Render sign-in, catalogue and order screens for the current role. |
| Flask | Handles requests, checks permissions, validates form input and applies fulfilment rules. |
| SQLite | Stores accounts, products and orders. Database transactions keep stock and order records consistent. |
| Gunicorn and Docker | Run the packaged app. A mounted volume persists the database between container runs, and the health endpoint checks database readiness. |

## Run locally

Use Python 3.12. Run these commands from this directory.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export ERP_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
flask --app app init-demo
flask --app app run
```

Open http://127.0.0.1:5000. Initialisation prints the generated password for each newly created account. Keep the output private. Use separate browser sessions to switch roles. Run the demo with a new database by choosing a fresh path through ERP_DB.

## Container

```sh
docker build -t medical-procurement .
docker volume create medical-procurement-data
docker run --rm -e ERP_SECRET_KEY -v medical-procurement-data:/data medical-procurement flask --app app init-demo
docker run --rm -p 127.0.0.1:8000:8000 -e ERP_SECRET_KEY -v medical-procurement-data:/data medical-procurement
```

The container runs as a non-root user. The /health endpoint checks that the database is accessible and initialised. Set ERP_HTTPS=1 when the application is served over HTTPS.

## Design

Account roles are checked on the server. Product stock is decremented with a guarded SQL update in the same transaction as order creation, so concurrent orders cannot oversell stock. The order stores the price per unit in pence at purchase time. Distributors can advance only orders for their own products and stale fulfilment forms are rejected. Forms use session-based CSRF tokens.

This portfolio version runs as one web application with one SQLite database. It covers single-product orders and manual fulfilment. A production deployment would need account administration, billing integration, audit history, and operational controls such as managed backups.
