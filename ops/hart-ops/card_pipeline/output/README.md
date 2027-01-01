# Print outputs — car cards

| File | Role | In git |
|------|------|--------|
| `HART_Equipment_Card_Template.docx` | Word mail-merge template of the equipment card, nine to a page | yes |
| `HART_All_Car_Cards.docx` | Full fleet print run | **mirror only** |

Nothing regenerates `HART_Equipment_Card_Template.docx`. It is a finished file: its generator was removed when the cards moved to the car-cards plugin (2027-01-01), which has no mail-merge card. Edit it in Word.

Regenerate the fleet's cards, from `ops/hart-ops`:

```bash
.venv/bin/python card_pipeline/generate_all_cards.py   # large; writes HART_All_Car_Cards.docx
```

Full deck: `ops/car-cards/print/HART_All_Car_Cards.docx`
