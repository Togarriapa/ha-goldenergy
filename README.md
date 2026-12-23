# Goldenergy for Home Assistant

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Togarriapa/ha-goldenergy/main/custom_components/goldenergy/brand/dark_logo.png">
  <img src="https://raw.githubusercontent.com/Togarriapa/ha-goldenergy/main/custom_components/goldenergy/brand/logo.png" alt="Goldenergy logo" height="96">
</picture>

[![Add to my Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Togarriapa&repository=ha-goldenergy&category=integration)

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-togarriapa-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/togarriapa)

Unofficial custom integration that reads your [Goldenergy](https://goldenergy.pt) (Portugal) customer area. Gas and electricity, every account on your login, and the Energy dashboard.

## Features

- **Every account and service.** One device per billing account with gas or electricity, all from one login. Gas entities exist only on accounts that have a gas service.
- **Energy dashboard.** Daily meter readings and invoices are imported as long-term statistics, with history (up to about 400 days back on first run). Meter index sensors can also be used directly.
- **Meter readings.** Index per register (Vazio, Ponta, Cheia...) and in total, consumption since the previous reading, with the period as attributes.
- **Money.** Amount owed, billed in the last 12 months, average price per kWh of the last invoice.
- **Supply details** (diagnostic): contracted power and tariff (simples, bi-horário, tri-horário).
- **Submit a reading** with the `goldenergy.submit_reading` service.
- **Calendar** with invoice due dates and the next reading date, an **event** that fires for every new invoice, a binary sensor for an unpaid invoice, and diagnostics with personal data removed.
- Available in English and Portuguese.

| Sensor | What it shows |
|---|---|
| Balance | Account balance in € |
| Latest invoice | Amount in €, with the issue date and document number as attributes |
| Latest invoice due date / status | Payment deadline; `paid` or `pending` |
| Amount owed | Sum of what is still unpaid on the invoices, in € |
| Billed in the last 12 months | Total of the invoices issued in the last 12 months, in € |
| Average price per kWh | Last invoice amount divided by the kWh read in its billing period (unknown if the readings do not cover it, and on accounts with both gas and electricity) |
| Last / next meter reading | Date of the last reading with each register as attributes; when the next one is due |
| Electricity last month | kWh for the latest month the portal has (real + estimated) |
| Electricity meter index, Index Vazio/Ponta/Cheia | Cumulative kWh, `total_increasing` |
| Electricity since previous reading | kWh between the last two readings |
| Gas meter index | Cumulative m³; plus the same in kWh |
| Gas since previous reading | m³ and kWh between the last two readings |
| Contracted power, Tariff | Diagnostic |

It refreshes every 6 hours.

## Install

**HACS:** click **Add to my Home Assistant** above (or add `https://github.com/Togarriapa/ha-goldenergy` as a custom repository, type *Integration*), install **Goldenergy**, restart Home Assistant.

**By hand:** copy `custom_components/goldenergy` into your Home Assistant `config/custom_components/` folder and restart.

Then: *Settings → Devices & services → Add integration → Goldenergy*, and log in with the same client number (or NIF) and password as clientes.goldenergy.pt.

## Energy dashboard

Statistics appear after the first refresh (a few seconds to a minute after setup). Ids use the billing account number in lower case, for example `CG0000001` becomes `cg0000001`.

1. *Settings → Dashboards → Energy → Add consumption* and choose `Goldenergy electricity CG0000001` (`goldenergy:electricity_cg0000001`). There are also one per tariff period (`..._vazio`, `..._ponta`, `..._cheia`) when the meter has several registers.
2. Under that entry choose *Use an entity tracking the total costs* and pick `Goldenergy cost CG0000001` (`goldenergy:cost_cg0000001`). Each invoice is spread evenly over the days of its billing period, so the cost follows what you were billed.
3. Gas: *Add gas source* and choose `Goldenergy gas energy CG0000001` (`goldenergy:gas_energy_cg0000001`, kWh) or `goldenergy:gas_cg0000001` (m³), with the same cost statistic if the account has no electricity.

The sensors `Electricity meter index` and `Gas meter index (energy)` can be picked in the dashboard as well, but they only start counting from when you add them; the imported statistics have the history.

Gas meters count m³ and invoices are in kWh. Set the factor in *Settings → Devices & services → Goldenergy → Configure* (default 11.2 kWh/m³; your invoice shows the real value). A new factor applies from the next data on, statistics already imported keep the old one.

## Submit a meter reading

```yaml
action: goldenergy.submit_reading
data:
  device_id: 0123456789abcdef0123456789abcdef  # the Goldenergy account device
  energy: electricity            # or gas
  values: [1234, 2345, 3456]     # one whole number per register, in the meter's order (Vazio, Ponta, Cheia)
  date: "2026-12-23"             # optional, defaults to today
  confirm_above_average: false   # set true after Goldenergy says the consumption is above average
```

Gas takes one value. If the count does not match the meter's registers the call fails and says which are expected. If Goldenergy refuses the reading (for example it is lower than the last one, or above your average and not confirmed), the call fails with that reason.

## How it works and its limits

- It uses the JSON API behind the customer portal (`api-clientes-bc.goldenergy.pt`), the same calls the portal's own pages make. It is not an official API and can change without notice.
- The website's login sends a reCAPTCHA token. This integration uses the plain login route without one (`/api/user-auth/token`). If Goldenergy starts requiring reCAPTCHA there, setup fails with "Goldenergy refused the login".
- Accounts that ended before today are skipped, as are electric-mobility-only accounts. One service per kind (electricity, gas) per account is read.
- A new account on the login adds its devices after the next refresh (the entry reloads itself).
- A changed password triggers Home Assistant's re-authentication prompt (enter the new password; the client number stays).
- Your password is stored in Home Assistant's config entry, like any other integration login.
- Calendar events cover the invoices the portal returns (up to 50).

## Test

```
python tests/test_api.py
python tests/test_statistics.py
```

Check the parsing, money, statistics and reading-submission logic offline (needs `aiohttp`; `pytest tests` works too).

## Support

If this integration saves you time, you can [buy me a coffee](https://buymeacoffee.com/togarriapa). Thank you!

## License

MIT, see [LICENSE](LICENSE).
