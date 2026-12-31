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
function mergeForecasts(rows){
  Object.keys(rows||{}).forEach(function(key){
    if(!/^(pl|laliga):[0-9-]+:\d+$/.test(key))return;
    var old=FORECASTS[key],next=rows[key];
    if(!next)return;
    if(old&&!old.preview){
      // A confirmed XI can arrive later. It cannot change the published pick.
      if(!next.preview&&next.h===old.h&&next.a===old.a&&next.gw===old.gw&&next.at===old.at){
        if(!old.xi&&next.xi)old.xi=next.xi;
        if(!old.absence&&next.absence)old.absence=next.absence;
      }
      return;
    }
    if(next.preview&&!(Date.parse(next.at)<Date.parse(next.lockAt)))return;
    if(next.preview&&old&&Date.parse(next.at)>=Date.parse(old.lockAt))return;
    if(next.preview&&old&&!(Date.parse(next.at)>Date.parse(old.at)))return;
    FORECASTS[key]=next;
  });
}
function forecastTime(at){
  return new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Jerusalem",day:"numeric",month:"short",
    hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).format(new Date(at))+" Israel";
}
function leagueForecast(match){
  if(!match||typeof FORECASTS==="undefined")return null;
  var season=activeSeasonKey(D.league);
  if(match.season&&match.season!==season)return null;
  var id=match.source_fixture_id==null?match.id:match.source_fixture_id;
  var row=FORECASTS[[D.league,season,id].join(":")];
  if(!row||row.h!==match.h||row.a!==match.a||row.gw!==match.e)return null;
  if(row.preview&&(D.arch||match.st||match.fin||!(Date.parse(row.at)<Date.parse(row.lockAt))))return null;
  var early=row.preview&&Date.now()<Date.parse(row.lockAt);
  var at=row.preview?row.lockAt:row.at;
  var status=early?"Early forecast · locks ":"Locked ";
  var reasons=[status+(at?forecastTime(at):"")+" ("+row.strategy+")",
    "Home "+row.hp+"% | Draw "+row.dp+"% | Away "+row.ap+"%",
    "Expected goals: "+row.phg+" - "+row.pag];
  if(row.form)reasons.push("Recent form (points): "+row.form[0]+"% / "+row.form[1]+"%");
  if(row.elo)reasons.push("Team strength (Elo): "+row.elo.join(" / "));
  if(row.absence)reasons.push(row.absence.source+" absences: "+row.absence.counts.join(" / ")+" · trial "+row.absence.score.join("-"));
  if(row.xi)reasons.push("Confirmed XI trial: "+row.xi.score.join("-")+" · "+forecastTime(row.xi.at));
  if(row.conflict>0)reasons.push("Form and league position disagree");
  return Object.assign({},row,{preview:!!early,reasons:reasons});
}
function lockedForecast(match){
  var row=leagueForecast(match);
  return row&&!row.preview?row:null;
}
function archivedCupForecast(match){
  if(!match||typeof FORECASTS==="undefined")return null;
  var p=FORECASTS["wc:2026:"+match.id];
  if(!p||p.h!==match.h||p.a!==match.a)return null;
  return Object.assign({},p,{reasons:["Archived forecast · "+forecastTime(p.at),
    "Home "+p.hp+"% | Draw "+p.dp+"% | Away "+p.ap+"%"]});
}
function forecastBanner(slate){
  var early=slate.all.filter(function(x){return x.p.preview});
  if(!early.length)return "";
  var times=early.map(function(x){return x.p.lockAt}).sort();
  var multiple=times[0]!==times[times.length-1];
  return '<div class="forecast-time" data-lock="'+Date.parse(times[0])+'"><b>Early forecast'+(early.length===slate.all.length?'':' · '+early.length+' games')+
    '</b><span>'+(multiple?'First lock ':'Locks ')+forecastTime(times[0])+'</span></div>';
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
  // Display up to five, but only the recorded shortlist counts toward its results.
  var leaders=shortlist;
  if(D.league!=="wc"){
    leaders=all.filter(function(x){return x.p.slate}).sort(function(a,b){
      return forecastPct(b.p)-forecastPct(a.p)||(a.p.rank||99)-(b.p.rank||99)||
        String(a.m.source_fixture_id||a.m.id).localeCompare(String(b.m.source_fixture_id||b.m.id));
    }).slice(0,5);
  }
  return {all:all,shortlist:shortlist,leaders:leaders,rank:rank,byId:byId};
}
function forecastNote(ms){
  if(D.league==="wc"&&D.arch)return "No pre-match forecasts saved for this day";
  if(D.league==="wc")return "Predictions unlock 36 hours before kickoff, after real teams are known";
  return ms.every(function(m){return m.fin||m.st})?"No verified forecasts":"Forecast pending";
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
