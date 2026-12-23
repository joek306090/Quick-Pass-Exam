/* Readable comparison grids, preserving supplied content without invented mnemonics. */
function renderComparisons(parent, concept) {
  const cc=concept.core_concept||{};
  const make=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  const valid=x=>Array.isArray(x)?x.filter(v=>v && typeof v==='object'):[];
  function section(title, hint) {
    const s=make('section',undefined,'compare-section');s.append(make('h3',title),make('p',hint,'compare-hint'));parent.append(s);return s;
  }
  function table(container, headers, rows) {
    const t=make('table',undefined,'compare-table');const head=make('thead'),tr=make('tr');
    headers.forEach(label=>{const th=make('th',label);th.setAttribute('scope','col');tr.append(th);});head.append(tr);t.append(head);
    const body=make('tbody');
    for(const values of rows){const row=make('tr');values.forEach((value,i)=>{const cell=make(i===0?'th':'td');if(i===0)cell.setAttribute('scope','row');cell.setAttribute('data-label',headers[i]);
      if(i===0)cornellInline(cell,value);else {const lines=String(value||'未提供').split(/；|\n/).filter(x=>x.trim());for(const line of lines){const p=make('p');cornellInline(p,line);cell.append(p);}}
      row.append(cell);});body.append(row);}t.append(body);const scroll=make('div',undefined,'compare-table-scroll');scroll.append(t);container.append(scroll);
  }
  const types=valid(cc.type_comparison);
  if(types.length){
    const s=section('类型对比','先看类型，再横向对照判别方式与关键规则。');
    const groups=new Map();
    for(const item of types){const name=String(item.type||'未命名类型');const parts=name.split(/[:：]/);const group=parts.length===2?parts[0]:'分类速查';const label=parts.length===2?parts[1]:name;if(!groups.has(group))groups.set(group,[]);groups.get(group).push([label,item.syntax_example,item.key_rules]);}
    for(const [name,rows] of groups){s.append(make('h4',name));const hasRules=rows.some(row=>String(row[2]||'').trim());table(s,hasRules?['类型','判别 / 示例','关键规则']:['类型','判别 / 示例'],hasRules?rows:rows.map(row=>row.slice(0,2)));}
  }
  // Older packages put a mistake where the other concept's name belongs. Repeats
  // of a listed mistake are left to that section; the rest keep their own table.
  const plain=x=>String(x||'').replace(/[\s。；;，,、：:！!？?]+/g,'').replace(/当成|当作|视为|看成|看作/g,'当');
  // Keep in step with _STATEMENT in the Python review.
  const statement=x=>(x.match(/[\u4e00-\u9fff]/g)||[]).length>24||x.length>80||/^(?:把|将).+(?:当|看|算|说|视|归|作)|^误(?:把|将|以|认|当)|^(?:认为|以为|忘记|颠倒|直接选|说成)|^混淆.*[和与]|^漏(?:算|掉|写|看|计|加|减|乘|了)|^说(?!明|服|法).{6}|就是|等于|越.{1,3}越|[。！？]$/.test(x);
  const listed=new Set(valid(concept.common_mistakes).map(m=>plain(m.mistake)+'|'+plain(m.correct)));
  const current=String(concept.title||'当前考点'), contrasts=[], brief=[], wrong=[];
  for(const item of valid(cc.comparisons)){
    const vs=String(item.vs||'').trim();
    const dimensions=valid(item.dimensions).filter(row=>String(row.dimension||'').trim() && (String(row.current||'').trim() || String(row.compared||'').trim()));
    if(dimensions.length)contrasts.push({item,vs,dimensions});
    else if(listed.has(plain(vs)+'|'+plain(item.difference)))continue;
    else if(statement(vs))wrong.push([vs,item.difference]);
    else if(vs||item.difference)brief.push([vs||'对比对象',[item.difference,item.commonality&&'共同点：'+item.commonality].filter(Boolean).join('\n')]);
  }
  if(contrasts.length||brief.length){
    const s=section('易混对比','每行聚焦一个有效维度，直接横向核对概念差异。');
    for(const {item,vs,dimensions} of contrasts){
      const compared=vs&&!statement(vs)?vs:'对比对象';
      s.append(make('h4',`${current} ↔ ${compared}`));
      if(vs&&compared!==vs)s.append(make('p','对照对象：'+vs));
      if(String(item.commonality||'').trim())table(s,['关系','说明'],[['共同点',item.commonality]]);
      table(s,['对比维度',current,compared],dimensions.map(row=>[row.dimension,row.current,row.compared]));
    }
    if(brief.length)table(s,['对比概念','与本考点的主要区别'],brief);
  }
  if(wrong.length)table(section('常见误解','先看错误说法，再核对正确理解。'),['常见误解','正确理解'],wrong);
}
