# Goldenergy for Home Assistant

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-togarriapa-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/togarriapa)

Unofficial custom integration that reads your [Goldenergy](https://goldenergy.pt) (Portugal) customer area and shows it as sensors:

| Sensor | What it shows |
|---|---|
| Balance | Account balance in € |
| Latest invoice | Amount in €, with the issue date and document number as attributes |
| Latest invoice due date | Payment deadline |
| Latest invoice status | `paid` or `pending` |
| Last meter reading | Date of the last reading; the meter number and each register (Vazio, Ponta, Cheia…) as attributes |
| Next meter reading | When the next reading is due |
| Electricity last month | kWh for the latest month the portal has (real + estimated) |

It also adds:

- **Invoice unpaid** (binary sensor, problem): on when the newest invoice is not paid. Attributes: `amount`, `due_date`, `overdue` (the due date has passed).
- **Goldenergy invoices** (calendar): an all-day event on each invoice's due date, e.g. "Goldenergy invoice €12.34 (unpaid)", for the last 12 invoices the portal returns.

It refreshes every 6 hours.

## Install

**HACS:** add `https://github.com/Togarriapa/ha-goldenergy` as a custom repository (type *Integration*), install **Goldenergy**, restart Home Assistant.

**By hand:** copy `custom_components/goldenergy` into your Home Assistant `config/custom_components/` folder and restart.

Then: *Settings → Devices & services → Add integration → Goldenergy*, and log in with the same client number (or NIF) and password as clientes.goldenergy.pt.

## How it works and its limits

- It uses the JSON API behind the customer portal (`api-clientes-bc.goldenergy.pt`), the same calls the portal's own pages make. It is not an official API and can change without notice.
- The website's login sends a reCAPTCHA token. This integration uses the plain login route without one (`/api/user-auth/token`). If Goldenergy starts requiring reCAPTCHA there, setup fails with "Goldenergy refused the login".
- Only the newest account and its electricity service are read. Gas consumption is not shown yet.
- A changed password triggers Home Assistant's re-authentication prompt (enter the new password; the client number stays).
- Your password is stored in Home Assistant's config entry, like any other integration login.

## Test

```
python tests/test_api.py
```

Checks the parsing and date logic offline (needs `aiohttp`).

## Support

If this integration saves you time, you can [buy me a coffee](https://buymeacoffee.com/togarriapa). Thank you!

## License

MIT, see [LICENSE](LICENSE).
