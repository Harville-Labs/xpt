# Changelog

## 2.0.0 (in progress)

The code is done. The tests still expect 1.x amounts in many places.

- The 10% volume discount starts at 50 units of a line. It used to start at 100.
- Tax is charged on what the customer pays for a line, after discounts. It used
  to be charged on the price before discounts.
- Shipping is taxed. It used to be tax free.
- Shipping is free from 100.00. It used to be free from 150.00.
- Invoice numbers carry the year: `INV-2026-00012`. They used to be `INV-00012`.
- Printed amounts put the currency last: `1,234.50 EUR`. It used to be
  `EUR 1,234.50`.

Nothing else is meant to change.

## 1.8.0

- Credit notes can cover part of an invoice.
