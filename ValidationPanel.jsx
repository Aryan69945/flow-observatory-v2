import React, {useState} from 'react'

const pct = n => (100*n).toFixed(1)+'%'
export default function ValidationPanel({data}) {
  const [split,setSplit]=useState('test')
  if (!data) return <section role="status">Validation checkpoint unavailable. Run validate.py to generate the comparison.</section>
  const models=Object.entries(data.models)
  return <>
    <section><h2>Five-minute forecast validation</h2>
      <p>The random forest remains the replay model. Its Friday ROC-AUC was {data.models[data.selected].test.auc.toFixed(3)}. Every Friday attack category was absent from training and validation.</p>
      <label>Evaluation day <select value={split} onChange={e=>setSplit(e.target.value)}>
        <option value="validation">Thursday · validation</option><option value="test">Friday · test</option>
      </select></label>
      <div className="scroll"><table><caption>Attack-positive minute metrics · PR area uses average precision</caption>
      <thead><tr>{['Method','Cutoff','Precision','Recall','F1','AP','ROC-AUC','TN / FP / FN / TP'].map(k=><th key={k}>{k}</th>)}</tr></thead>
      <tbody>{models.map(([name,m])=><tr key={name}><th scope="row">{name}</th><td>{m.threshold.toFixed(2)}</td>
        {['precision','recall','f1','ap','auc'].map(k=><td key={k}>{pct(m[split][k])}</td>)}<td>{m[split].matrix.flat().join(' / ')}</td></tr>)}</tbody></table></div>
      <p>Detector persistence carries the current detector flag forward five minutes. Majority always predicts benign. Thursday F1 selected the learned model and cutoff.</p>
    </section>
    <section><h2>Friday attack-minute coverage</h2><p>Hits / eligible minutes. A binary forecast covers any attack in its target minute.</p>
    <div className="scroll"><table><thead><tr><th>Method</th>{Object.keys(models[0][1].category_hits).map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>
    {models.map(([name,m])=><tr key={name}><th scope="row">{name}</th>{Object.entries(m.category_hits).map(([k,v])=><td key={k}>{v.join(' / ')}</td>)}</tr>)}
    </tbody></table></div></section>
  </>
}

