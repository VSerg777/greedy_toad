"""Generate an offline shopping-intent page with the latest grocery catalogs."""
import csv
import json
import math
from pathlib import Path

from service_scripts.grocery_catalog import FILES, SHOPS, catalog_offer, price_and_basis

ROOT = Path(__file__).resolve().parent


def load_offers():
    offers = []
    for shop, (_, price_field, size_field, category_field, stock_field, _) in SHOPS.items():
        path = ROOT / 'product_lists' / FILES[shop]
        if not path.exists():
            continue
        with path.open(encoding='utf-8-sig', newline='') as stream:
            for index, row in enumerate(csv.DictReader(stream), 2):
                stock = row[stock_field]
                if stock in ('False', 'out_of_stock'):
                    continue
                price, size_text, quoted = price_and_basis(row[price_field], row[size_field])
                if not math.isfinite(price) or price <= 0:
                    continue
                name = row['name']
                url = row.get('product_url') or row.get('url') or ''
                normalized = catalog_offer(name, size_text, price, index, url, quoted)
                unit, size, estimated = '', None, False
                if normalized:
                    (_, unit, _), item = normalized
                    size, estimated = item['size'], item.get('estimated', False)
                offers.append(dict(shop=shop, name=name, category=row[category_field],
                                   price=price, unit=unit, size=size, estimated=estimated,
                                   listed=size_text, quoted=quoted, url=url, unknown=stock not in ('True', 'in_stock')))
    return offers


HTML = r'''<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Greedy Toad · Умный поиск</title>
<style>
:root{--ink:#20352c;--green:#256c4d;--paper:#f5f5ec;--line:#dce1d5;--muted:#647368}*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
main{max-width:1280px;margin:auto;padding:36px 24px 60px}header{display:flex;justify-content:space-between;align-items:center;margin-bottom:30px}
.brand{font:700 24px Georgia,serif;letter-spacing:-.7px}.tag{font-size:12px;color:var(--muted)}
.hero{background:#203e30;color:white;padding:clamp(24px,4vw,48px);border-radius:24px}h1{font:500 clamp(32px,5vw,58px)/1.05 Georgia,serif;margin:0 0 12px;letter-spacing:-1.6px}
.hero p{color:#d8e6db;margin:0 0 22px}.search{display:flex;gap:8px;background:white;padding:6px;border-radius:12px}
input,button,select{font:inherit}input{width:100%;border:0;outline:none;padding:12px;color:var(--ink);min-width:0}button{cursor:pointer;border:1px solid var(--line);border-radius:8px;background:white;color:var(--ink);padding:9px 13px}button:hover{border-color:var(--green)}.search button{background:#d9ee9b;border:0;font-weight:700;flex-shrink:0}.examples{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}.examples button{background:transparent;color:#fff;border-color:#789382;font-size:13px}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 250px;gap:24px;margin-top:28px}.intent{background:#e8eddc;padding:18px;border-radius:14px;margin-bottom:18px}.intent h2{font-size:18px;margin:0 0 4px}.intent p{margin:0;color:#475c49}.chips{display:flex;flex-wrap:wrap;gap:7px;margin-top:12px}.chips button[aria-pressed=true]{background:var(--green);color:white;border-color:var(--green)}.controls{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:18px 0}.shops{display:flex;gap:12px;flex-wrap:wrap}.shops input{width:auto;accent-color:var(--green)}select{padding:7px;border:1px solid var(--line);background:white;border-radius:8px}.group{background:#fff;border:1px solid var(--line);border-radius:15px;margin-bottom:16px;padding:17px}.group h3{margin:0;font-size:20px}.group small{color:var(--muted)}.columns{display:grid;grid-template-columns:repeat(var(--count),minmax(0,1fr));gap:10px;margin-top:13px}.column{min-width:0;border:1px solid var(--line);border-radius:10px;padding:12px}.column h4{margin:0 0 8px;font-size:13px}.offer{padding:11px 0;border-top:1px solid var(--line)}.offer:first-of-type{border-top:0}.title{font-weight:600;overflow-wrap:anywhere}.rate{font:600 23px/1.25 Georgia,serif;color:#205d3f;margin:6px 0}.winner{border-color:#83b18a;background:#f4faed}.meta{font-size:12px;color:var(--muted)}.offer-actions{display:flex;align-items:center;justify-content:space-between;gap:5px;margin-top:9px}.offer-actions a{color:var(--green);font-size:12px}.offer-actions button{font-size:12px;padding:5px 8px}.more{width:100%;margin-top:8px;font-size:12px}.empty{color:var(--muted);font-size:13px;padding:12px 0}.basket{position:sticky;top:15px;align-self:start;background:white;border:1px solid var(--line);border-radius:15px;padding:18px}.basket h2{font:600 23px Georgia,serif;margin:0 0 10px}.basket .item{border-top:1px solid var(--line);padding:10px 0;overflow-wrap:anywhere}.basket .item button{padding:2px 6px;float:right}.total{display:flex;justify-content:space-between;gap:10px;margin-top:12px;font-weight:700}.note{font-size:12px;color:var(--muted);margin:14px 0 0}.count{color:var(--muted);font-size:13px}
@media(max-width:850px){.layout{grid-template-columns:1fr}.basket{position:static}.columns{grid-template-columns:repeat(auto-fit,minmax(170px,1fr))}}
@media(max-width:480px){main{padding:20px 12px}.columns{grid-template-columns:1fr}.hero{border-radius:16px}.tag{font-size:10px}}
</style>
<main><header><div class="brand">Greedy Toad</div><div class="tag">Локальный прототип · без LLM</div></header>
<section class="hero"><h1>Что будем готовить?</h1><p>Найдите продукты по назначению и сравните предложения магазинов.</p>
<form class="search" id="search"><input id="query" aria-label="Что хотите купить" placeholder="Например, говядина для супа" value="масло"><button>Найти</button></form>
<div class="examples" id="examples"></div></section>
<div class="layout"><section><div class="intent"><h2 id="intent-title"></h2><p id="intent-description"></p><div class="chips" id="chips"></div></div>
<div class="controls"><div class="shops" id="shops"></div><label>Сортировка <select id="sort"><option value="unit">Цена за единицу</option><option value="pack">Цена упаковки</option></select></label></div>
<p class="count" id="count"></p><div id="results"></div></section>
<aside class="basket"><h2>Мой список</h2><div id="basket"></div><div class="total" id="total"></div><p class="note">Сумма за выбранные упаковки или указанные меры. Цены из сохранённых каталогов.</p></aside></div>
<p class="note" id="source"></p></main>
<script type="application/json" id="data">__DATA__</script>
<script>
const data=JSON.parse(document.querySelector('#data').textContent);
const names={Chizhik:'Чижик',Magnit:'Магнит','5_Ka':'Пятёрочка'};
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clean=s=>s.toLowerCase().replaceAll('ё','е');
const money=n=>n.toLocaleString('ru-RU',{maximumFractionDigits:2})+' ₽';
const units={kg:'кг',L:'л',piece:'шт.',egg:'шт.',bag:'пак.'};
const shops=Object.keys(names).filter(s=>data.some(p=>p.shop===s));
const selected=new Set(shops), basket=[];
let current, groupFilter='', expanded=new Set();
data.forEach((p,i)=>{p.id=i;p.text=clean(p.name);p.rate=p.size?p.price/p.size:null});
const oil=p=>/^масло(?:\s|$)/.test(p.text)&&!/моторн|космет|эфирн|для тела|для волос|машинн|смазоч/.test(p.text);
const oilType=p=>/сливоч|топлен/.test(p.text)?'Сливочное и топлёное масло':/с добавлен|смесь/.test(p.text)?'Смеси растительных масел':/подсолнеч/.test(p.text)?'Подсолнечное масло':/оливков/.test(p.text)?'Оливковое масло':'Другие масла';
const beef=p=>/говядин|говяж/.test(p.text)&&!/колбас|паштет|лапша|суп\s|пельмен|хинкал|котлет|бургер|тушеная|тушен|тушенк|копчен|вялен|консерв|корм|плов|холодец|чипс|соус|свин|индей|курин|сухар|рамен|с начинк|ветчин/.test(p.text);
const steak=p=>/стейк|стриплойн|рибай|ри-б|чак ай|фланк|тибон|вы́резк/.test(p.text);
const soupBeef=p=>beef(p)&&!steak(p)&&!/фарш|маринад|запеч|ростбиф|бефстроганов/.test(p.text)&&/суповой набор|мякоть|лопатк|грудинк|голяшк|ребр|гуляш|азу|тазобедрен|жаркое|бедр|^говядина(?:\s|$).*охлажден/.test(p.text);
function intent(query){
 const q=clean(query.trim());
 if(q.includes('масл')){
  const fry=/жар|фритюр/.test(q);
  const specific=/оливк/.test(q)?'Оливковое масло':/подсолнеч/.test(q)?'Подсолнечное масло':/сливоч/.test(q)?'Сливочное и топлёное масло':'';
  return {title:fry?'Масло для жарки':specific||'Какое масло вам нужно?',desc:fry?'Приоритет — рафинированные растительные масла. Состав и назначение проверяем по названию.':'Выберите вид масла. Цены разных видов показаны отдельно.',match:p=>oil(p)&&(!specific||oilType(p)===specific)&&(!fry||(/рафинир/.test(p.text)&&!/нерафинир|сливоч|холодного отжима/.test(p.text))),group:oilType};
 }
 if(/говядин|говяж/.test(q)){
  const soup=/суп|бульон|борщ|тушен/.test(q);
  return {title:soup?'Говядина для супа':'Говядина',desc:soup?'Показываем сырые отрубы и суповые наборы. Стейки, фарш и готовые блюда исключены.':'Выберите подходящий вид мяса по способу приготовления.',match:soup?soupBeef:beef,group:p=>/суповой|голяшк|ребр|грудинк/.test(p.text)?'С костью / для бульона':steak(p)?'Стейки':/фарш/.test(p.text)?'Фарш':'Мякоть и отрубы'};
 }
 const words=q.split(/[^\p{L}\p{N}]+/u).filter(w=>w.length>1&&!['для','купить','нужен','нужно','хочу'].includes(w));
 return {title:'Поиск по названию',desc:'Подбираем товары по словам из запроса. Для точных кулинарных сценариев используйте подсказки.',match:p=>words.length&&words.every(w=>p.text.includes(w)),group:()=>query.trim()||'Товары'};
}
function groups(){
 const result=new Map();
 for(const p of data){
  if(!selected.has(p.shop)||!current.match(p))continue;
  const label=current.group(p),unit=p.unit||'pack',key=label+'|'+unit;
  if(!result.has(key))result.set(key,{label,unit,rows:[]});
  result.get(key).rows.push(p);
 }
 return [...result.entries()].sort((a,b)=>a[1].label.localeCompare(b[1].label,'ru'));
}
function search(){current=intent($('query').value);groupFilter='';expanded.clear();render()}
function render(){
 $('intent-title').textContent=current.title;$('intent-description').textContent=current.desc;
 const entries=groups();
 const labels=[...new Set(entries.map(([,g])=>g.label))];
 if(groupFilter&&!labels.includes(groupFilter))groupFilter='';
 $('chips').innerHTML=['',...labels].map(label=>'<button aria-pressed="'+(label===groupFilter)+'" data-filter="'+esc(label)+'">'+esc(label||'Все варианты')+'</button>').join('');
 const visible=entries.filter(([,g])=>!groupFilter||g.label===groupFilter);
 $('count').textContent=visible.reduce((n,[,g])=>n+g.rows.length,0)+' предложений · '+selected.size+' магазина';
 const order=$('sort').value;
 const metric=p=>order==='unit'&&p.rate!==null?p.rate:p.price;
 $('results').innerHTML=visible.map(([key,g])=>{
  const best=g.unit!=='pack'?Math.min(...g.rows.map(metric)):null;
  return '<article class="group"><h3>'+esc(g.label)+'</h3><small>'+esc(g.unit==='pack'?'Фасовка неизвестна · цена упаковки':'Сравнение в ₽/'+units[g.unit])+'</small><div class="columns" style="--count:'+Math.max(1,selected.size)+'">'+shops.filter(s=>selected.has(s)).map(s=>{
   const list=g.rows.filter(p=>p.shop===s).sort((a,b)=>metric(a)-metric(b));
   const section=key+'|'+s,show=expanded.has(section)?list:list.slice(0,1);
   return '<div class="column '+(list.length&&best!==null&&metric(list[0])===best?'winner':'')+'"><h4>'+names[s]+'</h4>'+(!list.length?'<div class="empty">Нет подходящих предложений</div>':show.map(p=>card(p,g.unit)).join(''))+(list.length>1?'<button class="more" data-more="'+esc(section)+'">'+(expanded.has(section)?'Свернуть':'Ещё '+(list.length-1)+' вариантов')+'</button>':'')+'</div>';
  }).join('')+'</div></article>';
 }).join('')||'<div class="group empty">'+(selected.size?'Нет подходящих товаров. Попробуйте уточнить запрос.':'Выберите магазин.')+'</div>';
}
function card(p,unit){
 const link=/^https?:\/\//i.test(p.url)?'<a href="'+esc(p.url)+'" target="_blank" rel="noopener">Карточка ↗</a>':'';
 return '<div class="offer"><div class="title">'+esc(p.name)+'</div><div class="rate">'+(p.rate!==null?money(p.rate)+'/'+units[unit]:money(p.price))+'</div><div class="meta">'+money(p.price)+(p.quoted?' за указанную меру · ':' за упаковку · ')+esc(p.listed||'фасовка не указана')+(p.estimated?' · оценка':'')+(p.unknown?' · наличие неизвестно':'')+'</div><div class="offer-actions">'+link+'<button data-add="'+p.id+'">+ В список</button></div></div>';
}
function renderBasket(){
 $('basket').innerHTML=basket.map((p,i)=>'<div class="item"><button data-remove="'+i+'" aria-label="Удалить товар">×</button><b>'+esc(p.name)+'</b><br><span class="meta">'+names[p.shop]+' · '+money(p.price)+'</span></div>').join('')||'<p class="empty">Добавьте товары из предложений.</p>';
 $('total').innerHTML='<span>Итого</span><span>'+money(basket.reduce((sum,p)=>sum+p.price,0))+'</span>';
}
$('examples').innerHTML=['Масло','Масло для жарки','Оливковое масло','Говядина для супа','Говядина','Картофель','Молоко'].map(q=>'<button type="button" data-query="'+q+'">'+q+'</button>').join('');
$('examples').onclick=e=>{if(e.target.dataset.query){$('query').value=e.target.dataset.query;search()}};
$('search').onsubmit=e=>{e.preventDefault();search()};
$('shops').innerHTML=shops.map(s=>'<label><input type="checkbox" checked value="'+s+'"> '+names[s]+'</label>').join('');
$('shops').onchange=e=>{if(e.target.checked)selected.add(e.target.value);else selected.delete(e.target.value);render()};
$('sort').onchange=render;
$('chips').onclick=e=>{if('filter'in e.target.dataset){groupFilter=e.target.dataset.filter;render()}};
$('results').onclick=e=>{const d=e.target.dataset;if(d.more){if(expanded.has(d.more))expanded.delete(d.more);else expanded.add(d.more);render()}if('add'in d){basket.push(data[Number(d.add)]);renderBasket();}};
$('basket').onclick=e=>{if('remove'in e.target.dataset){basket.splice(Number(e.target.dataset.remove),1);renderBasket()}};
$('source').textContent='Локальные данные: '+data.length.toLocaleString('ru-RU')+' ценовых предложений. Наличие в Магните не подтверждено каталогом. Подбор по назначению основан на правилах прототипа.';
search();renderBasket();
</script></html>'''


if __name__ == '__main__':
    data = json.dumps(load_offers(), ensure_ascii=False, allow_nan=False).replace('<', r'\u003c')
    output = ROOT / 'smart_search.html'
    output.write_text(HTML.replace('__DATA__', data), encoding='utf-8')
    print(output)
