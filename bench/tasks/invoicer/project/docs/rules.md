# Pricing rules (2.0)

## Amounts

Amounts are whole cents. Half a cent rounds away from zero, so 0.5 becomes 1 and
-0.5 becomes -1.

## Lines

Order lines with the same SKU are merged into one line, in the place of the
first. A line's `gross` is its unit price times its quantity.

## Discounts

1. Volume: 10 units or more of a line give 5% off that line, and 50 or more give
   10%. The discount is what gets rounded, and the customer pays the rest.
2. Coupon: a percentage, or a fixed amount, taken from what is left after the
   volume discount. A fixed coupon is never worth more than the lines it applies
   to.

A fixed coupon is spread over the lines in proportion to their amounts. Each
share is rounded down, and the cents left over go one each to the lines with the
largest remainders. On a tie the earlier line gets the cent.

Gift cards are money, not goods. They get no discount of either kind.

## Shipping

Shipping depends on the total weight and the destination. It is free when the
goods are worth 100.00 or more. The value of the goods is taken after the volume
discount and before the coupon, so that using a coupon never costs a customer
their free shipping. Gift cards don't count towards it. An order that weighs
nothing has no shipping.

## Tax

Each line is taxed on its `net`, at the destination's rate for its category, and
rounded on its own. Gift cards are not taxed. Shipping is taxed at the
destination's standard rate, whatever is in the box.

## Credit notes

A credit note returns some units of an invoice. A line is credited in proportion
to the units returned, net and tax each rounded on their own. When the last units
of a line come back, the credit is whatever has not been credited yet, so the
credit notes of a fully returned line add up to the line exactly. Shipping is
credited with the note that completes the return of the whole invoice. Credit
notes for other invoices of the same customer play no part in any of this. All
amounts on a credit note are negative or zero.

## Statements

A statement covers one customer and one month. An invoice counts in the month it
was issued. A credit note counts in the month the credit note was issued, even
when its invoice is older. The opening balance is everything issued before the
month, less everything paid before it.
