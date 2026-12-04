import type { AlgoRow, MLMetrics, TreeNode } from '../api'
import { GROUP_COLOR, GROUP_LABEL } from './kit'

/** Схема дерева решений: узел — вопрос, ветки «да/нет», лист — итоговый класс и состав объектов. */
export function DecisionTree({ node }: { node: TreeNode }) {
  if (!node.question) {
    const total = Object.values(node.counts).reduce((a, b) => a + b, 0)
    return (
      <div className="tree-leaf" style={{ borderColor: GROUP_COLOR[node.majority] }}>
        <b style={{ color: GROUP_COLOR[node.majority] }}>{GROUP_LABEL[node.majority]}</b>
        <span className="tree-bar">{Object.entries(node.counts).filter(([, v]) => v).map(([g, v]) =>
          <i key={g} title={`${GROUP_LABEL[g]}: ${v}`} style={{ flex: v, background: GROUP_COLOR[g] }} />)}</span>
        <span className="mono">{total} объ. · Джини {node.gini}</span>
      </div>
    )
  }
  return (
    <div className="tree-node">
      <div className="tree-q"><b>{node.question}</b><span className="mono">{node.n} объ. · Джини {node.gini}</span></div>
      <div className="tree-kids">
        <div><span className="tree-branch">{node.left_label}</span><DecisionTree node={node.left!} /></div>
        <div><span className="tree-branch">{node.right_label}</span><DecisionTree node={node.right!} /></div>
      </div>
    </div>
  )
}

function pct(v: number | null) { return v === null ? '—' : `${Math.round(v * 100)}%` }

export function AlgoComparison({ met }: { met: MLMetrics }) {
  const rows: AlgoRow[] = met.comparison ?? []
  const best = Math.max(...rows.filter(r => r.key !== 'baseline').map(r => r.accuracy))
  return (
    <div style={{ display: 'grid', gap: 24 }}>
      <table className="data">
        <thead><tr><th>Алгоритм</th><th>Точность (CV)</th><th>Macro-F1</th><th>На обучающих</th><th>Переобучение</th><th>Время CV</th><th>Объяснимость</th></tr></thead>
        <tbody>{rows.map(r => {
          const gap = r.train_accuracy === null ? null : r.train_accuracy - r.accuracy
          return (
            <tr key={r.key} style={r.key === 'baseline' ? { color: 'var(--muted)' } : undefined}>
              <td><b>{r.name}</b></td>
              <td className={r.accuracy === best ? 'ok-mark' : ''}>{pct(r.accuracy)}{r.accuracy === best ? ' ★' : ''}</td>
              <td>{r.macro_f1.toFixed(2)}</td>
              <td>{pct(r.train_accuracy)}</td>
              <td className={gap !== null && gap > 0.25 ? 'bad-mark' : ''}>{gap === null ? '—' : `+${Math.round(gap * 100)} п.п.`}</td>
              <td className="mono">{r.cv_seconds.toFixed(2)} с</td>
              <td className="sub">{r.interpretable}</td>
            </tr>
          )
        })}</tbody>
      </table>
      <div className="panel">
        <h3>Точность на кросс-валидации</h3>
        {rows.map(r => (
          <div key={r.key} className="prob" style={{ gridTemplateColumns: '260px 1fr 54px' }}>
            <span>{r.name}</span>
            <span className="track"><i style={{ width: `${r.accuracy * 100}%`, background: r.key === 'baseline' ? 'var(--rule-2)' : r.accuracy === best ? 'var(--ok)' : 'var(--ink)' }} /></span>
            <span className="mono">{pct(r.accuracy)}</span>
          </div>))}
        <p className="sub" style={{ marginTop: 12 }}>
          «Переобучение» — насколько точность на обучающих данных выше, чем на объектах, которых модель не видела.
          kNN и нейросеть почти идеально «помнят» обучающую выборку, но важно только то, как они справляются с новыми зданиями.
        </p>
      </div>
    </div>
  )
}

export const ALGO_SHORT: Record<string, string> = { logreg: 'Регрессия', knn: 'kNN', tree: 'Дерево', mlp: 'Нейросеть' }
