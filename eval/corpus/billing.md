# Kestrel Cloud: Billing and Plans

## Plans
Kestrel Cloud has three plans. The Hobby plan is free and includes one project, 500 build minutes a month and 10 GB of outbound traffic. The Studio plan costs 19 USD per member per month and includes ten projects, 3,000 build minutes and 200 GB of outbound traffic. The Scale plan costs 79 USD per member per month and includes unlimited projects, 15,000 build minutes and 2 TB of outbound traffic. Annual billing takes 15 percent off Studio and Scale.

## Overages
When a Studio or Scale workspace goes past its included build minutes, extra minutes are billed at 0.008 USD each. Extra outbound traffic costs 0.06 USD per GB. Hobby projects are never charged for overages. Instead, builds are paused until the first day of the next month and traffic is throttled to 1 Mbps.

## Spending limits
Workspace owners can set a monthly spending limit under Settings, Billing. When spending reaches 80 percent of the limit, owners receive an email. At 100 percent, new builds and new preview environments stop, but production deployments keep running so that a limit never takes a live site down.

## Invoices and payment failures
Invoices are issued on the 3rd of each month and cover the previous calendar month. If a card is declined, Kestrel tries again after 2, 5 and 9 days. After the third failed retry the workspace becomes read-only. A read-only workspace keeps serving traffic for 14 days, after which its deployments are stopped. Data is kept for a further 60 days.

## Refunds
Monthly subscriptions can be refunded in full within 7 days of the first payment. Annual subscriptions can be refunded within 30 days, minus the value of any overages used. Renewals are not refundable. Refund requests go to billing@kestrel.example and are answered within two working days. Approved refunds take 5 to 10 days to appear on the card.

## Taxes
Prices exclude tax. Customers in the European Union who enter a valid VAT number are billed under the reverse charge. Indian customers are charged 18 percent GST and can add a GSTIN to have it shown on the invoice. Tax details changed after an invoice is issued apply to the next invoice only.

## Discounts
Registered non-profits get 40 percent off the Studio plan. Students get Studio free for 12 months after verifying a university email address. Discounts cannot be combined, and none of them apply to overages.
