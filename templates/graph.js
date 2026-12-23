/* Concept diagrams. Shared word for word by the offline page (templates/graph.js in the
 * Skill) and the website (package-graph.js). Labels are text, never markup; only relations
 * that the card states are drawn. */
function knowledgeGraphModel(value) {
  const strings=x=>Array.isArray(x)?x.filter(v=>typeof v==='string'&&v.trim()):[];
  const nodes=[...new Set(strings(value.nodes))],relations=strings(value.relations),edges=[],unmatched=[];
  for(const relation of relations){
    // A node name may itself contain arrows. Accept only one complete match.
    const exact=[],labelled=[];
    for(const match of relation.matchAll(/→|->/g)){
      const left=relation.slice(0,match.index).trim(),right=relation.slice(match.index+match[0].length).trim();
      if(!nodes.includes(left))continue;
      if(nodes.includes(right))exact.push([nodes.indexOf(left),nodes.indexOf(right),'']);
      else for(const target of nodes){
        if(!right.startsWith(target))continue;
        const suffix=right.slice(target.length).match(/^\s*[:：]\s*(.+)$/);
        if(suffix)labelled.push([nodes.indexOf(left),nodes.indexOf(target),suffix[1]]);
      }
    }
    const candidates=exact.length?exact:labelled;
    if(candidates.length===1)edges.push(candidates[0]);else unmatched.push(relation);
  }
  const incoming=nodes.map(()=>0),outgoing=nodes.map(()=>0),levels=nodes.map(()=>0);
  edges.forEach(([a,b])=>{incoming[b]++;outgoing[a]++;});
  const degree=incoming.slice(),queue=degree.map((d,i)=>d===0?i:-1).filter(i=>i>=0);
  for(let p=0;p<queue.length;p++){const a=queue[p];for(const [from,b] of edges)if(from===a){levels[b]=Math.max(levels[b],levels[a]+1);if(--degree[b]===0)queue.push(b);}}
  const acyclic=queue.length===nodes.length,tree=edges.length>0&&acyclic&&incoming.filter(d=>d===0).length===1&&incoming.every(d=>d<=1)&&edges.length===nodes.length-1;
  if(!acyclic)nodes.forEach((_,i)=>levels[i]=i);
  // A starting point sits right before what it feeds, not in a far first row.
  else nodes.forEach((_,i)=>{if(!incoming[i]&&outgoing[i])levels[i]=Math.min(...edges.filter(e=>e[0]===i).map(e=>levels[e[1]]))-1;});
  const chain=tree&&outgoing.every(d=>d<=1);
  // A longer process keeps its arrows; indentation would hide the order.
  const process=['flow','flowchart','process','sequence'].includes(value.type)&&Math.max(...levels)>2;
  const layout=chain&&nodes.length>2?'steps':tree&&!process?'tree':!edges.length?'comparison':acyclic?'flow':'network';
  return {nodes,relations,edges,unmatched,levels,incoming,outgoing,acyclic,layout};
}
const graphPlain=text=>String(text||'').replace(/[\s。；;，,、：:！!？?.“”"'‘’]+/g,'');
/* Boxes without any line say nothing about relations: they leave the diagram, and stay
 * readable below it unless the page already says the same. */
function withoutLooseNodes(value,pageText) {
  const model=knowledgeGraphModel(value);
  if(!model.edges.length||value.type==='quadrant')return {value,loose:[]};
  const linked=new Set(model.edges.flatMap(([a,b])=>[a,b])),known=graphPlain(pageText);
  const loose=model.nodes.filter((_,i)=>!linked.has(i));
  return {value:{...value,nodes:model.nodes.filter((_,i)=>linked.has(i))},loose:loose.filter(n=>!known.includes(graphPlain(n)))};
}
function wrapGraphText(text,size) {
  // Keep Latin words and numbers whole, and never start a line with punctuation.
  const lines=[''];let used=0;
  for(const token of text.match(/[A-Za-z0-9_./%+-]+|[\s\S]/gu)||[]){
    const width=/^[\x20-\x7e]+$/.test(token)?token.length*.56:1;
    if(used&&used+width>size&&!/^[，。；：、！？）」』”》,.;:!?)\]]/.test(token)){lines.push('');used=0;}
    lines[lines.length-1]+=token;used+=width;
  }
  return lines.map(line=>line.trim()).filter(Boolean);
}
function renderKnowledgeGraph(parent,source,pageText='') {
  if(!source||!source.type||source.type==='none')return;
  const {value,loose}=withoutLooseNodes(source,pageText);
  const model=knowledgeGraphModel(value),{nodes,relations,edges,unmatched,levels,layout}=model;
  if(!nodes.length&&!relations.length)return;
  const make=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  parent.append(make('h3','知识图谱'));
  if(typeof value.caption==='string'&&value.caption.trim())parent.append(make('p',value.caption,'compare-hint'));
  const box=make('div',undefined,'knowledge-graph');box.title='根据笔记整理的示意图，非教材原图';parent.append(box);
  const keys=['权力高·利益低','权力高·利益高','权力低·利益低','权力低·利益高'];
  const quadrant=value.type==='quadrant'&&nodes.length===4&&keys.every(k=>nodes.includes(k));
  box.setAttribute('data-layout',quadrant?'quadrant':layout);
  const card=(i,label)=>{
    const item=make('div',undefined,'graph-item');
    if(label)item.append(make('em',label,'graph-label'));
    const m=/^([^：:，,。；;]{1,16}[：:])(\s*\S[\s\S]*)$/.exec(nodes[i]),text=make('span',m?undefined:nodes[i]);
    if(m)text.append(make('strong',m[1]),make('span',m[2]));
    item.append(text);return item;
  };
  if(quadrant){
    box.append(make('p','权力 ↑ · 利益 →','graph-axis'));
    const grid=make('div',undefined,'graph-quadrants');box.append(grid);
    for(const key of keys){const cell=make('div',undefined,'graph-quadrant');cell.append(make('strong',key));for(const relation of relations){const p=relation.split(/\s*(?:→|->)\s*/);if(p.length===2&&p[0]===key)cell.append(make('p',p[1]));}grid.append(cell);}
    return;
  }
  if(layout==='steps'){
    const list=make('ol',undefined,'graph-steps');
    for(let at=levels.indexOf(0),label='';at>=0;){
      const li=make('li');li.append(card(at,label));list.append(li);
      const next=edges.find(e=>e[0]===at);at=next?next[1]:-1;label=next?next[2]:'';
    }
    box.append(list);
  }else if(layout==='tree'){
    const branch=(i,label)=>{
      const li=make('li'),children=edges.filter(e=>e[0]===i);li.append(card(i,label));
      if(children.length){const ul=make('ul');for(const [,to,text] of children)ul.append(branch(to,text));li.append(ul);}
      return li;
    };
    const tree=make('ul',undefined,'graph-tree'+(Math.max(...levels)>2?' graph-deep':''));
    tree.append(branch(levels.indexOf(0),''));box.append(tree);
  }else if(nodes.length)box.append(drawGraph(model));
  // Anything that could not be drawn is written out instead of being announced.
  const rest=[...unmatched,...loose];
  if(rest.length){const list=make('ul',undefined,'graph-rest');for(const text of rest)list.append(make('li',text));box.append(list);}
}
/* Merging or circular relations need real arrows: left to right while that stays compact,
 * otherwise top to bottom. */
function drawGraph({nodes,edges,relations,levels,layout}) {
  const small=typeof matchMedia==='function'&&matchMedia('(max-width:700px)').matches;
  const skips=edges.some(([a,b])=>levels[b]-levels[a]>1);
  const vertical=layout==='network'||small||layout==='flow'&&(skips||Math.max(...levels)>2)||layout==='comparison'&&nodes.length>4;
  const ranks=[];nodes.forEach((_,i)=>(ranks[layout==='comparison'?(vertical?i:0):levels[i]]??=[]).push(i));
  if(layout==='comparison'&&!vertical)ranks.splice(0,1,...nodes.map((_,i)=>[i]));
  const most=Math.max(...ranks.map(r=>r.length)),W=!vertical?170:small?Math.min(200,Math.floor((312-(most-1)*14)/most)):200;
  // Labels that share a gap take turns, high and low, so neighbours never touch.
  const tight=vertical&&ranks.some((_,r)=>edges.filter(e=>e[2]&&levels[e[0]]===r&&levels[e[1]]===r+1).length>1);
  const beside=([a,b])=>vertical&&levels[b]-levels[a]!==1;
  const nodeLines=nodes.map(n=>wrapGraphText(n,(W-22)/15)),labelLines=edges.map(e=>e[2]?wrapGraphText(e[2],vertical&&!small?9:tight?6:7):[]);
  const wide=lines=>Math.max(0,...lines.map(line=>line.length*13)),margin=back=>Math.max(4,...edges.map((e,i)=>beside(e)&&(levels[e[1]]<=levels[e[0]])===back?48+wide(labelLines[i]):0));
  const left=margin(false),right=margin(true),H=Math.max(46,...nodeLines.map(lines=>lines.length*21+22));
  const along=vertical?Math.max(40,...labelLines.map(lines=>lines.length*17*(tight?2:1)+(tight?44:28))):layout==='comparison'?20:Math.max(56,...labelLines.map(lines=>wide(lines)+36)),between=vertical?14:24;
  const stepX=W+(vertical?between:along),stepY=H+(vertical?along:between),across=vertical?most:ranks.length,down=vertical?ranks.length:most;
  const width=left+right+across*stepX-(stepX-W),height=down*stepY-(stepY-H)+10,at=[];
  ranks.forEach((rank,r)=>rank.forEach((i,k)=>{const offset=k+(most-rank.length)/2;at[i]={x:left+(vertical?offset:r)*stepX,y:5+(vertical?r:offset)*stepY};}));
  const ns='http://www.w3.org/2000/svg',el=(tag,attrs={},text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;};
  const svg=el('svg',{viewBox:`0 0 ${width} ${height}`,width,height,role:'img','aria-label':'关系图：'+(relations.length?relations:nodes).join('；')});
  const id='knowledge-arrow-'+(drawGraph.sequence=(drawGraph.sequence||0)+1),defs=el('defs'),marker=el('marker',{id,viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:7,markerHeight:7,orient:'auto-start-reverse'});
  marker.append(el('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#5778ab'}));defs.append(marker);svg.append(defs);
  const texts=[],turn=new Map();
  if(tight)ranks.forEach((_,r)=>edges.map((e,i)=>[i,at[e[0]].x+at[e[1]].x]).filter(([i])=>edges[i][2]&&!beside(edges[i])&&levels[edges[i][0]]===r)
    .sort((m,n)=>m[1]-n[1]).forEach(([i],k,all)=>turn.set(i,all.length<2?.5:k%2?.72:.28)));
  edges.forEach((edge,index)=>{
    const [a,b,label]=edge,p=at[a],q=at[b];let d,x,y;
    if(beside(edge)){                       // Jumps run on the left, returns on the right.
      const back=levels[b]<=levels[a],x1=back?p.x+W:p.x,x2=back?q.x+W:q.x,out=back?width-right+44:left-44,y1=p.y+H/2,y2=q.y+H/2+(a===b?14:0);
      d=`M ${x1} ${y1} C ${out} ${y1}, ${out} ${y2}, ${x2} ${y2}`;x=(back?width-right+40:left-40)+(back?1:-1)*wide(labelLines[index])/2;y=(y1+y2)/2;
    }else{
      const x1=vertical?p.x+W/2:p.x+W,y1=vertical?p.y+H:p.y+H/2,x2=vertical?q.x+W/2:q.x,y2=vertical?q.y:q.y+H/2,bend=along/2;
      d=vertical?`M ${x1} ${y1} C ${x1} ${y1+bend}, ${x2} ${y2-bend}, ${x2} ${y2}`:`M ${x1} ${y1} C ${x1+bend} ${y1}, ${x2-bend} ${y2}, ${x2} ${y2}`;const t=turn.get(index)??.5;x=x1+(x2-x1)*(3*t*t-2*t*t*t);y=vertical?y1+along*(1.5*t*(1-t)+t*t*t)-2:(y1+y2)/2;
    }
    svg.append(el('path',{d,fill:'none',stroke:'#7f9fcb','stroke-width':2,'marker-end':`url(#${id})`,'data-edge':`${a}:${b}`}));
    if(label)texts.push([labelLines[index],x,y]);
  });
  const write=(lines,x,y,step,attrs)=>{const text=el('text',{'text-anchor':'middle',...attrs});lines.forEach((line,j)=>text.append(el('tspan',{x,y:y+(j-(lines.length-1)/2)*step+5},line)));svg.append(text);};
  nodes.forEach((_,i)=>{const p=at[i];svg.append(el('rect',{x:p.x,y:p.y,width:W,height:H,rx:9,fill:'#fff',stroke:'#a9c3e6'}));write(nodeLines[i],p.x+W/2,p.y+H/2,21,{fill:'#243348','font-size':15});});
  for(const [lines,x,y] of texts)write(lines,x,y,17,{fill:'#8a5a12','font-size':13,stroke:'#f8fbff','stroke-width':6,'stroke-linejoin':'round','paint-order':'stroke'});
  const scroll=document.createElement('div');scroll.className='graph-scroll';scroll.tabIndex=0;scroll.setAttribute('aria-label','关系图，可横向滚动');scroll.append(svg);
  return scroll;
}
