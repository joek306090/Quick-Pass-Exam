/* Concept diagrams. Shared word for word by the offline page (templates/graph.js in the
 * Skill) and the website (package-graph.js). Labels are text, never markup; only relations
 * that the card states are drawn. */
function knowledgeGraphModel(value) {
  const strings=x=>Array.isArray(x)?x.filter(v=>typeof v==='string').map(v=>v.trim()).filter(Boolean):[];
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
    if(candidates.length!==1||candidates[0][0]===candidates[0][1]){unmatched.push(relation);continue;}
    const [from,to,label]=candidates[0],same=edges.find(e=>e[0]===from&&e[1]===to);
    if(!same)edges.push([from,to,label]);      // Two conditions on one arrow share its label.
    else if(label&&!same[2].split('；').includes(label))same[2]=same[2]?same[2]+'；'+label:label;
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
  const linked=new Set(model.edges.flatMap(([a,b])=>[a,b])),known=new Set(String(pageText).split(/[\n。；;！!？?]/).flatMap(t=>[t,t.replace(/^[^：:]*[：:]/,'')]).map(graphPlain));
  const loose=model.nodes.filter((_,i)=>!linked.has(i));
  return {value:{...value,nodes:model.nodes.filter((_,i)=>linked.has(i))},loose:loose.filter(n=>!known.has(graphPlain(n)))};
}
function wrapGraphText(text,size) {
  // Keep Latin words and numbers whole, and never start a line with punctuation.
  const lines=[''];let used=0;
  const tokens=(text.match(/[A-Za-z0-9_./%+-]+|[\s\S]/gu)||[]).flatMap(t=>t.length*.56>size?t.match(new RegExp(`.{1,${Math.max(1,Math.floor(size/.56))}}`,'g')):[t]);
  for(const token of tokens){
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
    const other=relations.filter(relation=>{const p=relation.split(/\s*(?:→|->)\s*/);return p.length!==2||!keys.includes(p[0]);});
    if(other.length){const list=make('ul',undefined,'graph-rest');for(const text of other)list.append(make('li',text));box.append(list);}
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
 * otherwise top to bottom. Lines that skip a row run outside the boxes, and labels are
 * moved along their own line until none touches a box or another label. */
function drawGraph({nodes,edges,relations,levels,layout}) {
  const small=typeof matchMedia==='function'&&matchMedia('(max-width:700px)').matches;
  const ranks=[];
  const skips=edges.some(([a,b])=>levels[b]-levels[a]>1);
  const spot=nodes.map((_,i)=>nodes.slice(0,i).filter((_,j)=>levels[j]===levels[i]).length);
  const crossing=edges.some(([a,b,x],i)=>x&&edges.slice(i+1).some(([c,d,y])=>y&&levels[a]===levels[c]&&(spot[a]-spot[c])*(spot[b]-spot[d])<0));
  const vertical=layout==='network'||small||layout==='flow'&&(skips||crossing||Math.max(...levels)>2)||layout==='comparison'&&nodes.length>4;
  nodes.forEach((_,i)=>(ranks[layout==='comparison'?i:levels[i]]??=[]).push(i));
  const most=Math.max(...ranks.map(r=>r.length)),W=!vertical?170:small?Math.max(96,Math.min(200,Math.floor((312-(most-1)*14)/most))):200;
  const outside=([a,b])=>vertical&&levels[b]-levels[a]!==1,returns=([a,b])=>levels[b]<=levels[a];
  const gapLabels=ranks.map((_,r)=>edges.filter(e=>e[2]&&!outside(e)&&levels[e[0]]===r).length);
  const shared=vertical&&Math.max(...gapLabels)>1;
  const nodeLines=nodes.map(n=>wrapGraphText(n,(W-22)/15)),labelLines=edges.map(e=>e[2]?wrapGraphText(e[2],vertical&&!small?9:shared?6:7):[]);
  const wide=lines=>Math.max(0,...lines.map(line=>[...line].reduce((w,c)=>w+(c<'\u007f'?7.5:13),0)));
  // One lane per outside line, short spans nearest to the boxes.
  const lane=new Map();
  for(const back of [false,true])edges.map((e,i)=>i).filter(i=>outside(edges[i])&&returns(edges[i])===back)
    .sort((i,j)=>Math.abs(levels[edges[i][1]]-levels[edges[i][0]])-Math.abs(levels[edges[j][1]]-levels[edges[j][0]])).forEach((i,k)=>lane.set(i,k));
  const reach=i=>18+lane.get(i)*22;
  const margin=back=>Math.max(6,...[...lane.keys()].filter(i=>returns(edges[i])===back).map(i=>reach(i)+Math.max(8,wide(labelLines[i])/2+4)));
  const left=margin(false),right=margin(true),H=Math.max(46,...nodeLines.map(lines=>lines.length*21+22));
  const tall=Math.max(0,...labelLines.map(lines=>lines.length*17)),between=vertical?14:24;
  let plan;
  for(let room=0;room<5;room++){
    const along=vertical?Math.max(40,tall*(shared?2:1)+(shared?44:28))+room*30:layout==='comparison'?20:Math.max(56,...labelLines.map(lines=>wide(lines)+36))+room*30;
    const stepX=W+(vertical?between:along),stepY=H+(vertical?along:between+room*16),across=vertical?most:ranks.length,down=vertical?ranks.length:most;
    const width=left+right+across*stepX-(stepX-W),height=down*stepY-(stepY-H)+10+(lane.size?24:0),at=[],top=lane.size?17:5;
    ranks.forEach((rank,r)=>rank.forEach((i,k)=>{const offset=k+(most-rank.length)/2;at[i]={x:left+(vertical?offset:r)*stepX,y:top+(vertical?r:offset)*stepY};}));
    const lines=edges.map((edge,i)=>{
      const [a,b]=edge,p=at[a],q=at[b];
      if(outside(edge)){
        const back=returns(edge),x=back?width-right+reach(i):left-reach(i),px=p.x+W/2,qx=q.x+W/2;
        // Leave below the box and enter above the target, so the line never hides under a neighbour.
        const alone=ranks[levels[a]].length===1&&ranks[levels[b]].length===1;
        const y1=alone?p.y+H/2+(back?-6:6):p.y+H+9,y2=alone?q.y+H/2+(back?6:-6):q.y-11;
        const d=alone?`M ${back?p.x+W:p.x} ${y1} H ${x} V ${y2} H ${back?q.x+W:q.x}`:`M ${px} ${p.y+H} V ${y1} H ${x} V ${y2} H ${qx} V ${q.y}`;
        return {d,spots:[.5,.35,.65,.25,.75,.15,.85].map(t=>[x,y1+(y2-y1)*t])};
      }
      const x1=vertical?p.x+W/2:p.x+W,y1=vertical?p.y+H:p.y+H/2,x2=vertical?q.x+W/2:q.x,y2=vertical?q.y:q.y+H/2,bend=along/2;
      const d=vertical?`M ${x1} ${y1} C ${x1} ${y1+bend}, ${x2} ${y2-bend}, ${x2} ${y2}`:`M ${x1} ${y1} C ${x1+bend} ${y1}, ${x2-bend} ${y2}, ${x2} ${y2}`;
      const ease=t=>3*t*t-2*t*t*t,run=t=>1.5*t*(1-t)+t*t*t;
      return {d,spots:(vertical?[.5,.28,.72,.38,.62,.2,.8]:[.5,.42,.58,.34,.66]).map(t=>vertical?[x1+(x2-x1)*ease(t),y1+along*run(t)-2]:[x1+along*run(t),y1+(y2-y1)*ease(t)])};
    });
    const boxes=nodes.map((_,i)=>[at[i].x,at[i].y,at[i].x+W,at[i].y+H]),placed=[];
    const frame=(i,[x,y])=>{const w=wide(labelLines[i])/2+2,h=labelLines[i].length*17/2+1;return [x-w,y-h,x+w,y+h];};
    const hit=(a,b)=>a[0]<b[2]&&b[0]<a[2]&&a[1]<b[3]&&b[1]<a[3];
    const labelled=edges.map((e,i)=>i).filter(i=>labelLines[i].length);
    let tries=0,best=null;
    const place=k=>{
      if(k===labelled.length)return true;
      const i=labelled[k];
      for(const point of lines[i].spots){
        if(++tries>4000)return false;
        const f=frame(i,point);
        if(boxes.some(b=>hit(f,b))||placed.some(o=>hit(f,o.f)))continue;
        placed.push({i,point,f});if(!best||placed.length>best.length)best=[...placed];
        if(place(k+1))return true;placed.pop();
      }
      return false;
    };
    const clean=place(0),chosen=clean?placed:best||[];
    for(const i of labelled)if(!chosen.some(o=>o.i===i))chosen.push({i,point:lines[i].spots[0]});
    plan={width,height,at,lines,chosen};
    if(clean)break;
  }
  const {width,height,at,lines,chosen}=plan;
  const ns='http://www.w3.org/2000/svg',el=(tag,attrs={},text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;};
  const svg=el('svg',{viewBox:`0 0 ${width} ${height}`,width,height,role:'img','aria-label':'关系图：'+(relations.length?relations:nodes).join('；')});
  const id='knowledge-arrow-'+(drawGraph.sequence=(drawGraph.sequence||0)+1),defs=el('defs'),marker=el('marker',{id,viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:7,markerHeight:7,orient:'auto-start-reverse'});
  marker.append(el('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#5778ab'}));defs.append(marker);svg.append(defs);
  edges.forEach(([a,b],i)=>svg.append(el('path',{d:lines[i].d,fill:'none',stroke:'#7f9fcb','stroke-width':2,'stroke-linejoin':'round','marker-end':`url(#${id})`,'data-edge':`${a}:${b}`})));
  const write=(rows,x,y,step,attrs)=>{const text=el('text',{'text-anchor':'middle',...attrs});rows.forEach((line,j)=>text.append(el('tspan',{x,y:y+(j-(rows.length-1)/2)*step+5},line)));svg.append(text);};
  nodes.forEach((_,i)=>{const p=at[i];svg.append(el('rect',{x:p.x,y:p.y,width:W,height:H,rx:9,fill:'#fff',stroke:'#a9c3e6'}));write(nodeLines[i],p.x+W/2,p.y+H/2,21,{fill:'#243348','font-size':15});});
  for(const {i,point:[x,y]} of chosen)write(labelLines[i],x,y,17,{fill:'#8a5a12','font-size':13,stroke:'#f8fbff','stroke-width':6,'stroke-linejoin':'round','paint-order':'stroke'});
  const scroll=document.createElement('div');scroll.className='graph-scroll';scroll.tabIndex=0;scroll.setAttribute('aria-label','关系图，可横向滚动');scroll.append(svg);
  return scroll;
}
