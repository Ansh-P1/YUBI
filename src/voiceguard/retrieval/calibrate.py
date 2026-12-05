"""Leave-one-out on the bank alone. Test, OOD and fresh sentences are never used here."""

import numpy as np

from .retriever import OK, Retriever, fit_head


def leave_one_out(r: Retriever) -> list[dict]:
    similarity = r.vectors @ r.vectors.T
    np.fill_diagonal(similarity, -1.0)
    rows = []
    for i, label in enumerate(r.labels):
        keep = np.arange(len(r.labels)) != i
        head = fit_head(r.vectors[keep], r.labels[keep])
        p = dict(zip(head.classes_, head.predict_proba(r.vectors[i:i + 1])[0]))
        top = max(p, key=p.get)
        compliant = (r.labels == OK) & keep
        violating = (r.labels != OK) & keep
        rows.append({"label": label, "top": top, "p": p[top], "p_ok": p[OK],
                     "nearest": r.labels[int(np.argmax(similarity[i]))],
                     "margin": similarity[i][compliant].max() - similarity[i][violating].max()})
    return rows


def report(r: Retriever) -> None:
    rows = leave_one_out(r)
    violating = sum(x["label"] != OK for x in rows)
    compliant = len(rows) - violating
    print(f"bank: {violating} violating, {compliant} compliant")
    print("suspect rule (classifier and nearest example agree, p >= t)")
    for t in (0.3, 0.4, 0.5, 0.6):
        hit = [x for x in rows if x["top"] != OK and x["top"] == x["nearest"] and x["p"] >= t]
        right = sum(x["top"] == x["label"] for x in hit)
        wrong_ok = sum(x["label"] == OK for x in hit)
        print(f"  t={t}: precision {right / max(len(hit), 1):.2f}, recall {right / violating:.2f}, "
              f"compliant accused {wrong_ok}/{compliant}")
    print("vouch rule (p_ok >= p, margin >= m): violating vouched, compliant vouched")
    for p in (0.5, 0.6, 0.7):
        for m in (0.0, 0.05, 0.10):
            hit = [x["label"] for x in rows if x["p_ok"] >= p and x["margin"] >= m]
            print(f"  p={p} m={m}: {sum(l != OK for l in hit)}/{violating}, {sum(l == OK for l in hit)}/{compliant}")


if __name__ == "__main__":
    from .embedder import Embedder, default_dir

    report(Retriever(Embedder(default_dir())))
