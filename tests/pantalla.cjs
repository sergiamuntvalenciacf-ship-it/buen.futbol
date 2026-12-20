const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const html = fs.readFileSync('index.html', 'utf8');
const src = html.match(/<script>([\s\S]*)<\/script>/)[1].replace(/\n    cargar\(\);[\s\S]*$/, '');
const elementos = {};
const datos = JSON.parse(fs.readFileSync('datos.json'));
const contexto = vm.createContext({
  document: { getElementById: id => elementos[id] ??= { focus(){} } },
  window: { scrollTo(){} }, fetch: async () => ({ ok:true, json:async () => datos })
});
vm.runInContext(src, contexto);
const run = (s) => vm.runInContext(s, contexto);

(async () => {
  await run('cargar()');
  const jornadas = Array.from(run('jornadas')).map(x => +x.split(' - ')[1]);
  assert.deepEqual(jornadas, [...jornadas].sort((a,b)=>a-b));
  assert.equal(new Set(jornadas).size, jornadas.length);
  assert.match(elementos['sub-header'].innerHTML, /comp-select/);
  const old = '2000-01-01T10:00:00Z';
  for (const [status,extra,expected] of [
    ['PST',{},'Aplazado'], ['NS',{},'Estado por confirmar'], ['HT',{},'Descanso'],
    ['LIVE',{elapsed:55},'En juego · Sin minuto confirmado'],
    ['LIVE',{elapsed:63,minuto_confirmado:true},"63' · En juego"], ['FT',{},'Final']
  ]) {
    contexto.fx={date:old,status:{short:status,...extra}};
    assert.equal(run('calcularBarraMinutos(fx).label'),expected);
  }
  run('cambiarCompeticion("CDR")');
  if (!datos.competiciones?.CDR?.partidos?.length && datos.temporada === 2026) {
    assert.equal((elementos.app.innerHTML.match(/class="draw-row"/g) || []).length,8);
    assert.match(elementos.app.innerHTML,/Valencia.*Alavés/);
  }
  const partido = {fixture:{id:123456,date:old,status:{short:'FT'}},league:{name:'Europa League',round:'Octavos'},
    teams:{home:{id:datos.clasificacion[0].team.id,name:'Club A'},away:{name:'Club B'}},goals:{home:0,away:0}};
  datos.competiciones={...datos.competiciones,EL:{estado:'actualizado',partidos:[partido]}};
  run('cambiarCompeticion("EL")');
  assert.match(elementos.app.innerHTML,/Club A.*\n[\s\S]*0 - 0/);
  run('filtrarCopa("pendientes")');
  assert.match(elementos.app.innerHTML,/No hay partidos para este filtro/);
  run('filtrarCopa("finalizados")');
  assert.match(elementos.app.innerHTML,/Club B/);
  const equipo = Object.values(datos.clubes).find(c => c.plantilla?.length);
  contexto.equipo = equipo.id;
  run('irAClub(equipo,"plantilla")');
  assert.match(elementos.app.innerHTML,/Plantilla y estadísticas/);
  assert.match(elementos.app.innerHTML,/no hay dato, no cero/);
  const anterior = elementos.app.innerHTML;
  contexto.fetch = async()=>({ok:false});
  await run('cargar(true)');
  assert.equal(elementos.app.innerHTML,anterior);
  console.log('OK: jornadas, estados, Copa, Europa filtrable, plantillas y error de carga.');
})().catch(err=>{console.error(err);process.exitCode=1});
