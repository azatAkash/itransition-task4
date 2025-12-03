Here is a **short, clean, professional README** suitable for GitHub 👇
(You can copy-paste directly into your repo.)

---

# Book Sales — BI Dashboard

Interactive analytics dashboard for book-sales datasets (DATA1 / DATA2 / DATA3).
**Live demo:** [https://itransition-task4-jecyacjpufyrh4v6oeeqhv.streamlit.app/](https://itransition-task4-jecyacjpufyrh4v6oeeqhv.streamlit.app/)

The project consists of:

- **create_data.py** — Cleans raw datasets and writes standardized outputs to `data_cleaned/`.
- **dashboard.py** — Streamlit BI dashboard that reads from `data_cleaned/`.
- **data/** — Raw input files (not included in repo).
- **data_cleaned/** — Auto-generated cleaned datasets.

---

## Features

✔ Currency normalization (EUR → USD @ 1.2)
✔ paid_price = quantity × unit_price
✔ Flexible timestamp parsing
✔ Daily revenue + Top 5 revenue days
✔ Author-set detection + most popular author(s)
✔ User reconciliation (1-field-change assumption)
✔ Top customer with aliases
✔ Interactive daily revenue chart

---

## Quickstart

### 1. Clone repo

```bash
git clone <repo-url>
cd <repo-folder>
```

### 2. Install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate        # macOS/Linux
pip install -r requirements.txt
```

### 3. Add raw datasets

Place your raw data here:

```
data/DATA1/
data/DATA2/
data/DATA3/
```

Each folder should contain:

```
users.csv
books.yaml (or .csv)
orders.parquet (or .csv)
```

### 4. Generate cleaned data

```bash
python create_data.py
```

Outputs appear in:

```
data_cleaned/DATA1/
data_cleaned/DATA2/
data_cleaned/DATA3/
```

### 5. Run dashboard

```bash
streamlit run dashboard.py
```

---

## Deployment

For a public online dashboard:

### Streamlit Cloud (recommended)

1. Push repo to GitHub.
2. Go to [https://share.streamlit.io](https://share.streamlit.io)
3. Select your repo
4. Set entrypoint: `dashboard.py`
5. Deploy — done.

This is how the demo was deployed.

---

## Repository structure

```
create_data.py      # Clean + normalize datasets → data_cleaned/
dashboard.py        # Streamlit dashboard (reads from data_cleaned/)
requirements.txt
data/               # Raw inputs (not committed)
data_cleaned/       # Generated outputs
```

---

## License

MIT License (or your preference)

---

If you want, I can also generate a **very short deploy.md**, create a **GitHub-ready repo structure**, or add **CI to regenerate data_cleaned automatically**.
