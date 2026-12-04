"""Ещё два алгоритма с нуля — для сравнения с логистической регрессией и kNN.

1. Дерево решений (CART): на каждом шаге перебираем признаки и пороги и выбираем разбиение,
   сильнее всего уменьшающее неоднородность Джини. Работает на «сырых» признаках, поэтому
   его правила читаются как текст: «год ≤ 1850 и материал — камень → кладка».
2. Нейросеть (многослойный перцептрон): вход → скрытый слой (tanh) → softmax.
   Прямой проход, обратное распространение ошибки и градиентный спуск написаны вручную;
   numpy используется только как быстрый калькулятор для матриц.
"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np


# ---------------- дерево решений ----------------
def gini(labels: list[str]) -> float:
    n = len(labels)
    if not n:
        return 0.0
    return 1.0 - sum((c / n) ** 2 for c in Counter(labels).values())


def _best_split(X, y, idx, min_leaf):
    parent = gini([y[i] for i in idx])
    best = None  # (выигрыш, признак, порог, левые, правые)
    for j in range(len(X[0])):
        values = sorted({X[i][j] for i in idx})
        for a, b in zip(values, values[1:]):
            t = (a + b) / 2
            left = [i for i in idx if X[i][j] <= t]
            right = [i for i in idx if X[i][j] > t]
            if len(left) < min_leaf or len(right) < min_leaf:
                continue
            w = (len(left) * gini([y[i] for i in left]) + len(right) * gini([y[i] for i in right])) / len(idx)
            gain = parent - w
            if not best or gain > best[0] + 1e-12:
                best = (gain, j, t, left, right)
    return best


def train_tree(X: list[list[float]], y: list[str], classes: list[str], max_depth=4, min_leaf=2) -> dict:
    def node(idx, depth):
        counts = Counter(y[i] for i in idx)
        leaf = {"counts": {c: counts.get(c, 0) for c in classes}, "n": len(idx), "gini": round(gini([y[i] for i in idx]), 3)}
        if depth >= max_depth or len(counts) == 1 or len(idx) < 2 * min_leaf:
            return leaf
        split = _best_split(X, y, idx, min_leaf)
        if not split or split[0] <= 1e-9:
            return leaf
        _, j, t, left, right = split
        return {**leaf, "feature": j, "threshold": t, "left": node(left, depth + 1), "right": node(right, depth + 1)}
    return node(list(range(len(X))), 0)


def _leaf(tree: dict, x: list[float]) -> tuple[dict, list[tuple[int, float, bool]]]:
    path = []
    n = tree
    while "feature" in n:
        go_left = x[n["feature"]] <= n["threshold"]
        path.append((n["feature"], n["threshold"], go_left))
        n = n["left"] if go_left else n["right"]
    return n, path


def predict_tree(tree: dict, classes: list[str], x: list[float]) -> list[float]:
    leaf, _ = _leaf(tree, x)
    total = sum(leaf["counts"].values()) or 1
    # сглаживание Лапласа: лист из 3 объектов не должен давать «100% уверенности»
    return [(leaf["counts"][c] + 0.5) / (total + 0.5 * len(classes)) for c in classes]


def tree_depth(tree: dict) -> int:
    return 0 if "feature" not in tree else 1 + max(tree_depth(tree["left"]), tree_depth(tree["right"]))


def tree_leaves(tree: dict) -> int:
    return 1 if "feature" not in tree else tree_leaves(tree["left"]) + tree_leaves(tree["right"])


# ---------------- нейросеть (MLP) ----------------
def train_mlp(X: list[list[float]], y: list[str], classes: list[str], hidden=10, lr=0.15, epochs=1500, l2=0.003,
              seed=7) -> dict:
    """X уже стандартизован. Полный градиентный спуск по кросс-энтропии."""
    rng = np.random.default_rng(seed)  # фиксированное зерно — обучение воспроизводимо
    A = np.asarray(X, dtype=float)
    n, d = A.shape
    K = len(classes)
    Y = np.zeros((n, K))
    Y[np.arange(n), [classes.index(t) for t in y]] = 1.0
    W1 = rng.normal(0, 1 / math.sqrt(d), (d, hidden))  # инициализация Ксавье
    b1 = np.zeros(hidden)
    W2 = rng.normal(0, 1 / math.sqrt(hidden), (hidden, K))
    b2 = np.zeros(K)
    history = []
    for ep in range(epochs):
        # прямой проход
        H = np.tanh(A @ W1 + b1)
        Z = H @ W2 + b2
        Z -= Z.max(axis=1, keepdims=True)
        P = np.exp(Z)
        P /= P.sum(axis=1, keepdims=True)
        # обратное распространение: dL/dZ = P − Y для softmax + кросс-энтропии
        dZ = (P - Y) / n
        dW2 = H.T @ dZ + l2 * W2
        db2 = dZ.sum(axis=0)
        dH = (dZ @ W2.T) * (1 - H ** 2)  # производная tanh
        dW1 = A.T @ dH + l2 * W1
        db1 = dH.sum(axis=0)
        W1 -= lr * dW1
        b1 -= lr * db1
        W2 -= lr * dW2
        b2 -= lr * db2
        if ep % 150 == 0 or ep == epochs - 1:
            loss = -np.log(np.clip(P[Y == 1], 1e-12, None)).mean()
            history.append({"epoch": ep, "loss": round(float(loss), 4)})
    return {"W1": W1.round(5).tolist(), "b1": b1.round(5).tolist(), "W2": W2.round(5).tolist(), "b2": b2.round(5).tolist(),
            "hidden": hidden, "history": history}


def predict_mlp(m: dict, x: list[float]) -> list[float]:
    h = np.tanh(np.asarray(x) @ np.asarray(m["W1"]) + np.asarray(m["b1"]))
    z = h @ np.asarray(m["W2"]) + np.asarray(m["b2"])
    z -= z.max()
    p = np.exp(z)
    return (p / p.sum()).tolist()
