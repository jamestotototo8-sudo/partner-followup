# Demo data (invented)

Every partner, contact and date in this folder was written by hand for this
repository. The organisations do not exist. Web domains use the `.example`
top-level domain, which RFC 2606 reserves for documentation, so no address here
can reach a real inbox. These files are not real data and no result in the
README is drawn from them except where it is labelled as illustrative.

- `partners.csv`: one row per partner; `tags` is a `;`-separated list; `owner` is who works the partner.
- `stages.csv`: the stage history, one row per move, in date order.
- `contacts.csv`: the contact log; `direction` is `out` (we reached out) or `in` (they replied).

The `owner` column holds the initials of two invented teammates, `kb` and `jr`, six
partners each, so the owner filter on `GET /partners` and `GET /followups` has two
real segments to split.
