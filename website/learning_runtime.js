function learningRuntimeCopy(value){
  if(!value||typeof value!=="object")return{};
  var out=Array.isArray(value)?[]:{};
  Object.keys(value).forEach(function(key){
    var item=value[key];
    out[key]=item&&typeof item==="object"?learningRuntimeCopy(item):item;
  });
  return out;
}
function learningRuntimePlainObject(value){
  if(!value||typeof value!=="object")return false;
  var prototype=Object.getPrototypeOf(value);
  return prototype===null||prototype===Object.prototype;
}
function learningRuntimeFinite(value){
  return typeof value==="number"&&isFinite(value);
}
function learningRuntimeValues(state,key,defaultFactory,direct){
  var defaults=typeof defaultFactory==="function"&&learningRuntimePlainObject(defaultFactory())?defaultFactory():{};
  var source=learningRuntimePlainObject(state&&state[key])?state[key]:(direct&&learningRuntimePlainObject(state)?state:{}),out={};
  Object.keys(defaults).forEach(function(name){
    var value=learningRuntimeFinite(source[name])?source[name]:defaults[name];
    if(learningRuntimeFinite(value))out[name]=value;
  });
  return out;
}
function learningRuntimeLeague(){
  return typeof D!=="undefined"&&D&&typeof D.league==="string"?D.league:"";
}
function lockedForecast(match){
  if(!match||typeof FORECASTS==="undefined")return null;
  var season=activeSeasonKey(D.league);
  if(match.season&&match.season!==season)return null;
  var id=match.source_fixture_id==null?match.id:match.source_fixture_id;
  var row=FORECASTS[[D.league,season,id].join(":")];
  if(!row||row.h!==match.h||row.a!==match.a||row.gw!==match.e)return null;
  var reasons=["Locked: "+row.at+" ("+row.strategy+")",
    "Home "+row.hp+"% | Draw "+row.dp+"% | Away "+row.ap+"%",
    "Expected goals: "+row.phg+" - "+row.pag];
  if(row.form)reasons.push("Recent form (points): "+row.form[0]+"% / "+row.form[1]+"%");
  if(row.conflict>0)reasons.push("Form and league position disagree");
  return Object.assign({},row,{reasons:reasons});
}
function forecastPct(p){
  return p.rec==="home"?p.hp:p.rec==="away"?p.ap:p.dp;
}
function roundForecasts(ms,gw){
  var all=[],rank={},byId={};
  ms.forEach(function(m){
    if(!aiReadyMatch(m))return;
    var p=pred(m.h,m.a,gw,m);
    byId[m.id]=p;
    all.push({m:m,p:p});
    if(p.rank)rank[m.id]=p.rank;
  });
  var shortlist=all.filter(function(x){return !!rank[x.m.id]})
    .sort(function(a,b){return rank[a.m.id]-rank[b.m.id]});
  if(D.league==="wc"){
    function score(x){return .6*Math.max(x.p.hp,x.p.dp,x.p.ap)+.4*Math.abs(x.p.hp-x.p.ap)}
    shortlist=all.slice().sort(function(a,b){return score(b)-score(a)}).slice(0,5);
    shortlist.forEach(function(x,i){rank[x.m.id]=i+1});
  }
  return {all:all,shortlist:shortlist,rank:rank,byId:byId};
}
function forecastNote(ms){
  if(D.league==="wc")return "Predictions unlock 36 hours before kickoff, after real teams are known";
  return ms.every(function(m){return m.fin||m.st})?"No verified forecasts":"Awaiting round lock";
}
function learningRowsForSeason(rows,season){
  if(!Array.isArray(rows))return[];
  var selected=typeof season==="string"?season:"";
  return rows.filter(function(row){
    return row&&typeof row==="object"&&(!selected||row.season===selected);
  }).map(function(row){return learningRuntimeCopy(row)});
}
function learningModelState(league){
  var models=typeof EMBEDDED_MODELS!=="undefined"&&learningRuntimePlainObject(EMBEDDED_MODELS)?EMBEDDED_MODELS:{};
  var state=models[league];
  return learningRuntimePlainObject(state)?learningRuntimeCopy(state):{};
}
function activeWeights(){
  var state=learningModelState(learningRuntimeLeague());
  return learningRuntimeValues(state,"factors",defaultWeights,true);
}
function activeCalibration(){
  var state=learningModelState(learningRuntimeLeague());
  return learningRuntimeValues(state,"calibration",defaultCalibration,false);
}
function scoreModelChoice(){
  var league=learningRuntimeLeague(),state=learningModelState(league);
  var history=typeof LEARNING_HISTORY!=="undefined"&&LEARNING_HISTORY&&typeof LEARNING_HISTORY==="object"?LEARNING_HISTORY:{};
  var status=history[league]&&history[league].model_status&&typeof history[league].model_status==="object"?history[league].model_status:{};
  var strategy=status.active_strategy||state.active_strategy||"baseline";
  return {
    strategy:strategy,
    candidateStrategy:status.candidate_strategy||state.candidate_strategy||(strategy==="v4"?"baseline":"v4"),
    status:status.status||"collecting",
    useV4:strategy==="v4",
    reason:status.reason||("active "+strategy),
  };
}
