# Quick Tip: Naming Conventions for Agent Tools

*Clipped from a developer tips site, undated.*

A small thing that pays off: name your agent tools `verb_noun`, always.

- `search_orders`, not `orders` or `order_search_tool`
- `create_invoice`, not `invoice_maker`
- Use the same verb for the same operation class everywhere: `get_` for cheap
  reads, `search_` for queries, `create_`/`update_`/`delete_` for mutations.

Why it matters: the model reads tool names as prose. A consistent verb taxonomy
lets it predict what a tool does — and what calling it costs — without reading the
full description every time. Mixed conventions (`fetchUser`, `get_orders`,
`InvoiceCreate`) make every tool a fresh parsing problem.

That's it. Ten minutes of renaming, permanently less confusion.
