# Contributing to CreditCardTracker

## Adding or Updating Card Templates

Card templates live in `card_templates/<issuer>/<card_name>.yaml`. To contribute:

1. Fork the repository
2. Create or edit a YAML file in the appropriate issuer directory
3. Follow the template schema below
4. Add a changelog fragment, `changelog.d/<branch-slug>.md`, as in step 5 of Code Contributions below (CI's `changelog` job refuses a pull request without one)
5. Submit a pull request

### Template Schema

```yaml
name: Full Card Name
issuer: Issuer Name
network: Visa | Mastercard | Amex
annual_fee: 95
currency: USD

benefits:
  credits:
    - name: Credit Name
      amount: 50
      frequency: annual | monthly
      transaction_patterns:  # optional, bank sync: text on the statement line
        - UBER CREDIT
  bonus_categories:
    - category: Category Name
      multiplier: 3x
      portal_only: false  # optional
      cap: 25000          # optional, annual cap

notes: |
  Free-form notes about the card.

tags:
  - travel
  - cashback
```

### Naming Conventions

- **Issuer directory**: lowercase, underscores for spaces (e.g., `capital_one`)
- **Card file**: lowercase, underscores for spaces (e.g., `sapphire_preferred.yaml`)
- Use the card's most common/recognizable name

### Guidelines

- Keep data accurate and up-to-date
- List all major bonus categories
- Add relevant tags for discoverability
- Include credits that offset the annual fee

## Code Contributions

1. Fork the repo
2. Create a feature branch
3. Make your changes
4. Run tests: `cd backend && pytest` and `cd frontend && bun run test && bun run build`. New UI text goes through `t()`/`tNow()`/`msg()` from `frontend/src/lib/i18n.ts` and needs a Traditional Chinese entry in `frontend/src/lib/locales/zh-TW/`; the frontend tests list any string that is missing one.
5. Add a changelog fragment, `changelog.d/<branch-slug>.md`, with `bump: minor` or `bump: major` front matter only when the change raises more than PATCH (format and bump table in `changelog.d/README.md`). Do not edit `VERSION` or the sections of `CHANGELOG.md`: just before the merge, the maintainer restamps the branch, which folds the fragments and bumps the version. CI's `changelog` job checks this; run it locally with `BASE_REF=main python3 scripts/check_fragment.py`.
6. Submit a pull request

### Development Setup

```bash
# Backend
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload

# Frontend
cd frontend
bun install
bun run dev
```
