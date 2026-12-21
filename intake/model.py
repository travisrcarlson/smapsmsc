"""The model: can a page's evidence tell a listing with a planted error from an unchanged one?

Rows: each build listing whose page was read, as it is (label 0), and each of its planted copies (label 1). The
features are the evidence table's page columns as numbers; no id, venue or outcome is among them.

A listing that was over when its page was read (its last day before the read's day) is no row, and neither are
its copies: the desk checks a listing when it is gathered, and the page of an event that is over is often gone
or changed. Such listings are counted apart.

Two models are compared, as in the capstone's third project: logistic regression on scaled features, and
gradient-boosted trees, both weighted for the uneven classes and left at scikit-learn's other defaults. Neither
is tuned: the question here is whether a model adds anything to the coded rules.

The test is on venues the model never saw. The venues are split into ten parts; a listing and its copies are
always in one part, and every venue is held out once. For each part the threshold is fixed on the other nine
alone: inside them the rows are scored out of fold, five ways, and the threshold is the lowest score at which no
more than one unchanged listing in ten is flagged.

T1's first rows are counted on the held-out rows, for the rules alone, the rules with the logistic model and the
rules with the trees: the share of planted errors caught, in all and by kind, and the share of unchanged listings
flagged, each with a Wilson 95% interval. The model the desk keeps was fixed before any score was seen: the one
that catches the larger share of planted day, hour and venue errors, and the logistic model when the two are
within two points, because its weights can be read.

    python -m intake.model [--evidence DIR] [--out DIR] [--report FILE]

reads evidence.csv, rules.csv, planted.csv and planted_rules.csv and writes scores.csv, t1_part2.json and the
report. No file holds a title or page text; it prints the table's counts only.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin, clone
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import intake
from intake.evidence import day_counts, is_missing, read_evidence, write_csv
from intake.guard import _head_commit, refuse_final
from intake.planted import KINDS
from intake.snapshot import load_listings, snapshot_meta

SEED = 20261217
FOLDS = 10                       # parts the venues are split into for the test
INNER_FOLDS = 5                  # parts of the training venues, for the threshold
SHARE = 0.10                     # of unchanged training listings that the threshold may flag
WITHIN = 0.02                    # two models this close count as equal, and the logistic one is kept
DECIDING = ("day", "hour", "venue")
TOGETHER = "day, hour and venue"
FEATURES = ["shared_by", "ended_elsewhere", "chars", "thin", "days_coming", "days_found_share",
            "days_any_share", "title_whole", "title_words", "title_head", "day_text", "day_schema", "day_mark",
            "day_any", "end_day_text", "time_text", "time_schema", "time_mark", "time_any", "schema_hour_off",
            "venue_name", "venue_street", "venue_town", "price_text", "price_schema", "schema_event", "schema_name",
            "by_calendar"]
CHECKS = {"rules alone": None, "rules with the logistic model": "logistic", "rules with the trees": "trees"}


def _flag(value) -> bool:
    return value is True or value == "True" or (isinstance(value, (bool, np.bool_)) and bool(value))


def training_rows(evidence: pd.DataFrame, planted: pd.DataFrame, rules: pd.DataFrame, planted_rules: pd.DataFrame,
                  listings: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """The rows the models are taught and tested on, and the venue each row belongs to.

    Takes the evidence table, the copies' table, the two tables of coded rules and the listings. Gives the rows
    (every listing whose page was read and that was not over then, as `unchanged` with label 0, then every copy
    of such a listing with its kind and label 1; `rule_failed` says whether a coded rule failed) and, for each
    row, its listing's venue. A listing without a venue is a group of its own. A copy that is itself over is left
    out. None of the forty final-test listings may be among the rows."""
    refuse_final(evidence["listing_id"], "training_rows")
    refuse_final(planted["listing_id"], "training_rows")
    read = evidence[(evidence["outcome"] == "read") & ~_over(evidence)].copy()
    read["kind"], read["label"] = "unchanged", 0
    failed = {str(r["listing_id"]): _flag(r["failed"]) for r in rules.to_dict("records")}
    read["rule_failed"] = [failed.get(str(i), False) for i in read["listing_id"]]
    copies = planted[planted["listing_id"].isin(set(read["listing_id"])) & ~_over(planted)].copy()
    copies["label"] = 1
    copy_failed = {(str(r["listing_id"]), r["kind"]): _flag(r["failed"]) for r in planted_rules.to_dict("records")}
    copies["rule_failed"] = [copy_failed.get((str(i), k), False) for i, k in zip(copies["listing_id"], copies["kind"])]
    rows = pd.concat([read, copies], ignore_index=True)
    venue = {str(r["id"]): r.get("venue_id") for r in listings.to_dict("records")}
    groups = pd.Series([f"listing {i}" if is_missing(venue.get(str(i))) else str(venue[str(i)]) for i in rows["listing_id"]],
                       dtype=object)
    return rows, groups


def _over(frame: pd.DataFrame) -> pd.Series:
    return pd.Series([_flag(v) for v in frame["ended"]], index=frame.index, dtype=bool)


def features(frame: pd.DataFrame) -> pd.DataFrame:
    """The evidence columns as numbers: True as 1, False as 0, missing as missing.

    Takes rows of the evidence table. Gives one column for each name in FEATURES and nothing else: the share of
    listed days found stands in for their count, and `by_calendar` says that the page came through the calendar's
    reader. No id, venue, outcome or kind is among the columns."""
    def number(value) -> float:
        if is_missing(value) or value == "":
            return float("nan")
        return float(value) if not isinstance(value, str) else {"True": 1.0, "False": 0.0}.get(value, float("nan"))

    out = {}
    listed = [number(v) for v in frame["days_coming"]]
    for name in FEATURES:
        if name in ("days_found_share", "days_any_share"):
            found = [number(v) for v in frame[name.replace("_share", "")]]
            out[name] = [f / n if n and not math.isnan(f) else float("nan") for f, n in zip(found, listed)]
        elif name == "by_calendar":
            out[name] = [float("nan") if is_missing(v) else float(v == "firecrawl") for v in frame["via"]]
        else:
            out[name] = [number(v) for v in frame[name]]
    return pd.DataFrame(out, columns=FEATURES, index=frame.index, dtype="float64")


class SeenColumns(TransformerMixin, BaseEstimator):
    """Keeps the columns that held at least one value when the model was taught.

    scikit-learn 1.9.1's gradient-boosted trees stop with an error on a column that is missing in every training
    row. Such a column says nothing, so it is left out; a column with some values missing goes on as it is."""

    def fit(self, X, y=None):
        self.keep_ = ~np.isnan(np.asarray(X, dtype=float)).all(axis=0)
        return self

    def transform(self, X):
        return np.asarray(X, dtype=float)[:, self.keep_]


def models(seed: int = SEED) -> dict:
    """The two models, new and untrained: 'logistic' and 'trees'.

    For the logistic model a missing value becomes 0 and a further column marks that it was missing; the trees
    take a missing value as it is. Both weigh the two classes evenly."""
    logistic = make_pipeline(SimpleImputer(strategy="constant", fill_value=0.0, add_indicator=True, keep_empty_features=True),
                             StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=1000, random_state=seed))
    trees = make_pipeline(SeenColumns(), HistGradientBoostingClassifier(class_weight="balanced", random_state=seed))
    return {"logistic": logistic, "trees": trees}


def threshold(scores, unchanged, share: float = SHARE) -> float:
    """The lowest score from which a row is flagged, so that no more than `share` of the unchanged rows are.

    Takes the scores and, for each, whether its row is an unchanged listing. A row is flagged when its score is
    at or above the threshold. Rows that tie with the first unchanged row left unflagged are left unflagged too,
    so the share is never passed."""
    own = np.sort(np.asarray(scores, dtype=float)[np.asarray(unchanged, dtype=bool)])[::-1]
    if len(own) == 0:
        raise ValueError("threshold: no unchanged row to set it by")
    allowed = int(math.floor(share * len(own) + 1e-9))
    if allowed >= len(own):
        return float("-inf")
    return float(np.nextafter(own[allowed], np.inf))


def _splits(n_groups: int, wanted: int, seed: int) -> GroupKFold:
    return GroupKFold(n_splits=max(2, min(wanted, n_groups)), shuffle=True, random_state=seed)


def held_out_scores(rows: pd.DataFrame, groups: pd.Series, seed: int = SEED, folds: int | None = None,
                    inner: int | None = None, makers: dict | None = None) -> pd.DataFrame:
    """Every row scored by models that never saw its venue, and flagged by a threshold set without it.

    Takes the rows and their venues (from training_rows). Gives one row for each, in the same order: listing_id,
    kind, label, rule_failed, the part it was held out in (`fold`) and, for each model, its score, the threshold
    of that part and whether the row is flagged."""
    folds, inner = folds or FOLDS, inner or INNER_FOLDS
    X, y, g = features(rows).to_numpy(), rows["label"].to_numpy(dtype=int), groups.to_numpy(dtype=str)
    out = rows[["listing_id", "kind", "label", "rule_failed"]].reset_index(drop=True).copy()
    out["fold"] = -1
    names = list(makers or models(seed))

    def new(name: str):
        return clone(makers[name]) if makers else models(seed)[name]

    for name in names:
        out[f"score_{name}"], out[f"threshold_{name}"], out[f"flag_{name}"] = np.nan, np.nan, False
    for fold, (train, test) in enumerate(_splits(len(set(g)), folds, seed).split(X, y, g)):
        out.loc[test, "fold"] = fold
        for name in names:
            within = np.full(len(train), np.nan)
            for fit, score in _splits(len(set(g[train])), inner, seed).split(X[train], y[train], g[train]):
                within[score] = new(name).fit(X[train][fit], y[train][fit]).predict_proba(X[train][score])[:, 1]
            cut = threshold(within, y[train] == 0)
            scored = new(name).fit(X[train], y[train]).predict_proba(X[test])[:, 1]
            out.loc[test, f"score_{name}"], out.loc[test, f"threshold_{name}"] = scored, cut
            out.loc[test, f"flag_{name}"] = scored >= cut
    return out



def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float | None, float | None]:
    """The Wilson 95% interval for k of n; (None, None) when n is 0."""
    if n == 0:
        return None, None
    p, z2 = k / n, z * z
    centre, half = (p + z2 / (2 * n)) / (1 + z2 / n), z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0.0, centre - half) if k else 0.0, min(1.0, centre + half) if k < n else 1.0


def _count(flags) -> list:
    return share_of(int(np.sum(flags)), int(len(flags)))


def share_of(k: int, n: int) -> list:
    """[count, of, share, the Wilson 95% interval's two ends], to four decimals; nothing for the last three when n is 0."""
    low, high = wilson(k, n)
    return [k, n, round(k / n, 4) if n else None, None if low is None else round(low, 4),
            None if high is None else round(high, 4)]


def t1_rows(scores: pd.DataFrame) -> dict:
    """T1's first rows, counted on the held-out rows.

    Takes the table from held_out_scores. Gives, for the rules alone and for the rules with each model that was
    scored: the planted errors caught, in all and by kind, and the unchanged listings flagged, each as [count, of,
    share, the interval's low end, its high end], and how many unchanged listings in every hundred are sent on."""
    unchanged, kinds = scores["label"].to_numpy() == 0, scores["kind"].to_numpy()
    by_rule = np.array([_flag(v) for v in scores["rule_failed"]])
    present = [k for k in KINDS if (kinds == k).any()]
    checks = {}
    for label, name in CHECKS.items():
        if name is not None and f"flag_{name}" not in scores.columns:
            continue
        flagged = by_rule if name is None else by_rule | np.array([_flag(v) for v in scores[f"flag_{name}"]])
        sent = _count(flagged[unchanged])
        checks[label] = {"caught": {"all": _count(flagged[~unchanged]), **{k: _count(flagged[kinds == k]) for k in present},
                                    TOGETHER: _count(flagged[np.isin(kinds, DECIDING)])},
                         "unchanged flagged": sent, "sent on in every hundred": None if sent[2] is None else round(100 * sent[2], 1)}
    per_listing = scores.loc[~unchanged].groupby("listing_id").size()
    return {"rows": {"unchanged": int(unchanged.sum()), "planted": int((~unchanged).sum()),
                     "by kind": {k: int((kinds == k).sum()) for k in present}}, "checks": checks,
            "copies a listing": [int(per_listing.min()), int(per_listing.max())] if len(per_listing) else [0, 0]}


def kept_model(t1: dict) -> str:
    """The model the desk keeps, by the rule fixed in advance: the larger share of planted day, hour and venue
    errors caught; the logistic model when the two are within two points of each other."""
    def share(label: str) -> float:
        caught = t1["checks"][label]["caught"]
        k, n = sum(caught[kind][0] for kind in DECIDING if kind in caught), sum(caught[kind][1] for kind in DECIDING if kind in caught)
        return k / n if n else 0.0

    logistic, trees = share("rules with the logistic model"), share("rules with the trees")
    return "trees" if trees - logistic > WITHIN + 1e-12 else "logistic"


def logistic_weights(rows: pd.DataFrame, seed: int = SEED) -> list[tuple[str, float]]:
    """The logistic model's weights when taught on every row, largest first: one for each feature, and one for
    each column that marks a missing value."""
    X = features(rows)
    pipe = models(seed)["logistic"].fit(X.to_numpy(), rows["label"].to_numpy(dtype=int))
    marked = [f"{FEATURES[i]} is missing" for i in pipe[0].indicator_.features_]
    weights = pipe[-1].coef_[0]
    return sorted(zip([*FEATURES, *marked], (float(w) for w in weights)), key=lambda pair: -abs(pair[1]))


def write_report(t1: dict, weights: list[tuple[str, float]], path: Path) -> None:
    """Writes T1's first rows and the logistic model's weights as a Markdown report: counts only."""
    def cell(count: list) -> str:
        k, n, share, low, high = count
        return "none" if not n else f"{k} of {n} ({100 * share:.0f}%; {100 * low:.0f} to {100 * high:.0f})"

    kinds, pages = list(t1["rows"]["by kind"]), t1["pages"]
    few, many = t1["copies a listing"]
    copies_note = [] if few == many else [
        f"A listing has {few} to {many} copies, one for each kind of mistake that applies to it. So a row of a listing "
        f"with {many} is a little more likely to be a copy ({many} in {many + 1}) than a row of a listing with {few} "
        f"({few} in {few + 1}). A model can use that, though it is no evidence from the page. It is not corrected here.", ""]
    none = pages["none of its days to come found"]
    lines = ["# T1, part 2: the rules alone and the rules with a model", "",
             f"Rows: {t1['rows']['unchanged']} unchanged listings whose page was read and that were still on then, and "
             f"{t1['rows']['planted']} planted copies of them. Every row was scored by models that never saw its venue ({t1['folds']} parts), with a "
             f"threshold fixed on the training venues so that no more than {100 * t1['share']:.0f}% of their unchanged "
             "listings are flagged. Seed " + str(t1["seed"]) + ". In brackets: the share, and its Wilson 95% interval.", "",
             "| Check | Planted errors caught | " + " | ".join(kinds) + " | Unchanged listings flagged | Sent on in every hundred |",
             "|---|---|" + "---|" * len(kinds) + "---|---|"]
    for label, check in t1["checks"].items():
        lines.append(f"| {label} | {cell(check['caught']['all'])} | " + " | ".join(cell(check["caught"][k]) for k in kinds)
                     + f" | {cell(check['unchanged flagged'])} | {check['sent on in every hundred']} |")
    lines += ["", "| Kind | Copies |", "|---|---|", *[f"| {k} | {n} |" for k, n in t1["rows"]["by kind"].items()], "",
              f"The model kept is the **{t1['kept']}** model, by the rule fixed before any score was seen: the larger "
              "share of planted day, hour and venue errors caught, and the logistic model when the two are within two "
              "points.", "",
              "Planted day, hour and venue errors together, the three that the choice of model goes by: "
              + "; ".join(f"{label}, {cell(check['caught'][TOGETHER])}" for label, check in t1["checks"].items()) + ".", "",
              "[To confirm: the bars. The design proposes that the whole desk catches at least 9 in 10 planted day, time "
              "and place errors on held-out venues and sends no more than 1 unchanged listing in 10 to a person. Travis "
              "has not set the bars. These rows are the check without a key, before the agent of part 3.]", "",
              *copies_note, "An unchanged listing is taken as right. A real mistake among them counts as a false alarm when it is "
              "flagged, so the share of unchanged listings flagged overstates false alarms a little.", "",
              f"{pages['over']['listings']} listings were over when their page was read (their last day was before the "
              f"read's day); for {pages['over']['ended at another address']} of them the link then led to another "
              "address of its site. They are not rows of this test, and no copy was made of them: the desk checks a "
              "listing when it is gathered, and the page of an event that is over is often gone or changed. A planted "
              "day error never moves a listing wholly before the day its page was read.", "",
              "[To confirm: that listings which were over are left out of the test. Claude's call of 2026-12-16, made "
              "from the counts before any model was run. If the desk also has to judge listings that are over, this "
              "table understates how many unchanged listings it would send to a person.]", "",
              "## What the pages show", "",
              f"Of the {pages['read']} build listings whose page was read, {pages['still on']} were still on. A page "
              "drops the days that have passed, so only a day still to come when the page was read is looked for. "
              f"{pages['a day to look for']} of them have a day to look for; the other {pages['no day to look for']} "
              "are runs that began before the read, with no day listed.", "",
              "| The listing's next day on its page | Listings |", "|---|---|",
              *[f"| {form} | {n} |" for form, n in pages["its next day"].items()], "",
              f"On {none['listings']} pages none of the days still to come was found: {none['page too short to say']} "
              f"too short to say, {none['shared with other listings']} shared with other listings, "
              f"{none['ended at another address']} that ended at another address of the site, and "
              f"{none['none of these']} none of these (a page can be of more than one kind).", "",
              "## The logistic model's weights", "",
              "Taught on every row, on scaled features. A weight above zero pushes a listing towards doubtful.", "",
              "| Feature | Weight |", "|---|---|", *[f"| {name} | {weight:+.2f} |" for name, weight in weights], ""]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def _rules(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Compare the two models on held-out venues and write T1's first rows.")
    ap.add_argument("--evidence", type=Path, default=None, help="the folder of the four tables (default: the snapshot day's)")
    ap.add_argument("--out", type=Path, default=None, help="where to write scores.csv and t1_part2.json")
    ap.add_argument("--report", type=Path, default=None, help="the report (default: reports/t1_part2.md)")
    a = ap.parse_args(argv)
    day = snapshot_meta()["day"] if a.evidence is None or a.out is None else None
    folder = a.evidence or intake.DATA / "evidence" / day
    out = a.out or intake.DATA / "model" / day
    evidence, rules = read_evidence(folder / "evidence.csv"), _rules(folder / "rules.csv")
    rows, groups = training_rows(evidence, read_evidence(folder / "planted.csv"), rules,
                                 _rules(folder / "planted_rules.csv"), load_listings())
    scores = held_out_scores(rows, groups, folds=FOLDS, inner=INNER_FOLDS)
    t1 = t1_rows(scores)
    t1.update(kept=kept_model(t1), share=SHARE, pages=day_counts(evidence), folds=int(scores["fold"].nunique()),
              inner_folds=INNER_FOLDS, seed=SEED,
              venues=int(groups.nunique()), commit=_head_commit(), scores_sha256=write_csv(scores, Path(out) / "scores.csv"))
    (Path(out) / "t1_part2.json").write_text(json.dumps(t1, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_report(t1, logistic_weights(rows), a.report or intake.ROOT / "reports" / "t1_part2.md")
    print(json.dumps({"rows": t1["rows"], "kept": t1["kept"],
                      "checks": {label: {"caught": c["caught"]["all"][:3], "unchanged flagged": c["unchanged flagged"][:3]}
                                 for label, c in t1["checks"].items()}}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
