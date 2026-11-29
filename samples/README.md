# Synthetic demo fixtures

Everything in this directory is fictional, deterministic demo data. It supports
the Round 2 golden flow but does not claim live OCR, live voice recognition, or
provider accuracy.

- shop_seed.xlsx contains the shop, products, aliases, ledger, supplier, PO, and
  receipt scenario.
- invoice_sample contains a synthetic invoice visual and the normalized fixture
  returned by demo extraction.
- voice_utterances contains expected multilingual typed/voice-router examples.

The expected discrepancy is two missing oil bottles, two damaged detergent
packs, and an owner-review rate variance. Preserve source IDs when adding data.
