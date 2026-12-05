/* The shifts of Extra East: HART Railroad. The jobs, their hours, the tracks and the moves come from
   Mark Connolly's P&OV blog (see library/pittsburgh-ohio-valley-railway.html); the order of each shift,
   the draws and the events around them are invented for the game. Each decision names its source:
   GC/YL are the C&E study deck's GCOR and Yard Limits cards, PV a post on the blog.
   Plant names follow the year of each shift (data/plants-lineage.json). */
(function(){
"use strict";
/* ---------- decisions shared by several shifts (GCOR, in the study deck's words) ---------- */
const Q={
  speed:{sec:"gcor",src:"GC · 6.28",title:"Speed on plant track",right:"A speed that allows stopping within half the range of vision",
    wrong:[["Restricted speed, not over 20 MPH, looking out for broken rail"],["Not over 10 MPH, whatever the view ahead"],["Yard speed, unless the track is known to be clear"]],
    why:"GCOR 6.28: except on a main track or where a block system is in effect, move at a speed that allows stopping within half the range of vision short of a train, engine, car, men or equipment fouling the track, stop signal, or derail or switch lined improperly."},
  clear:{sec:"def",src:"GC · Glossary",title:"Clear of the switch",right:"Clear of the clearance point: where it is safe for equipment, and a person riding the side of equipment, to pass on the adjacent track",
    wrong:[["Just past the switch points"],["One car length from the switch, whatever the track"],["Anywhere, as long as the switch is lined back"]],
    why:"GCOR glossary: the clearance point is the location closest to a switch where it is safe for equipment, and a person riding the side of equipment, to pass equipment on an adjacent track."},
  foul:{sec:"def",src:"GC · Glossary",title:"Left short",right:"Equipment fouling a track",
    wrong:[["A cut in the clear"],["A reverse movement"],["Working limits"]],
    why:"GCOR glossary: equipment fouling a track is the end of rolling equipment left between the clearance point and the switch points leading to the track on which the equipment is standing."},
  men:{sec:"sig",src:"GC · 5.8.2",title:"The track gang",right:"Long, short (— o), then two shorts (o o) at intervals until the head end has passed them",
    wrong:[["A succession of short sounds"],["Two long sounds"],["Nothing: plant track has no whistle rules"]],
    why:"GCOR 5.8.2, signal (8): approaching men or equipment on or near the track, regardless of whistle prohibitions, sound — o, then (4) intermittently until the head end has passed them."},
  before:{sec:"sig",src:"GC · 5.8.2",title:"Before moving",right:"Sound the required whistle signal before moving",
    wrong:[["Nothing: these are not main tracks"],["Move at restricted speed without a signal"],["Ring the bell only"]],
    why:"GCOR 5.8.2: the whistle may be used at any time as a warning regardless of any whistle prohibitions. When other employees are working in the immediate area, sound the required whistle signal before moving."},
  variable:{sec:"def",src:"GC · Glossary",title:"The switch with the yellow bowl",right:"Where the wheels forced them, so it must be lined back by hand",
    wrong:[["Back in their first position, returned by a spring"],["Locked in the reversed position"],["Half open, until the next movement"]],
    why:"GCOR glossary: a variable switch, marked with a V or a bowl painted yellow, leaves the points where they were forced when it is trailed through. A spring switch returns them to their original position."},
  working:{sec:"def",src:"GC · Glossary",title:"Working limits",right:"Only as permitted by the employee in charge of the working limits",
    wrong:[["At restricted speed, not over 20 MPH"],["Freely, since it is not main track"],["Only after sounding signal (8)"]],
    why:"GCOR glossary: working limits are a segment of track within definite boundaries on which movements may be made only as permitted by the employee in charge."},
  conductor:{sec:"gcor",src:"GC · 1.47A",title:"Whose instructions?",right:"The conductor's, unless they endanger the safety of the train or violate the rules",
    wrong:[["The engineer's, on everything"],["The brakeman's, who is on the ground"],["The senior man's, whatever his job"]],
    why:"GCOR 1.47A: the conductor supervises the operation and administration of the train; everyone on it obeys the conductor's instructions unless they endanger the train's safety or violate the rules. On operating the engine itself, the crew obey the engineer (1.47B)."}
};
const ask=(H,base,o)=>H.ask(Object.assign({},base,o));
/* plant names by year, from the industry chart */
const plants=y=>[
  y<1990?"Shenango Inc.: coke plant, blast furnaces A and B, and the pig machine at A":"Shenango Inc.: coke plant and B furnace; A is being cut up",
  y<1990?"Shenango-Penn foundry, about two miles west":"Shenango-Penn foundry, closed in 1990",
  y<1982?"Marquette Cement (Gulf & Western), tower on the East Runner":"Lone Star Cement, tower on the East Runner",
  y<1986?"USS Chemicals, the chemical plant":"Aristech Chemical, the chemical plant",
  y<1985?"Calgon Corporation (Merck), activated carbon":"Calgon Carbon, activated carbon",
  "A. Stucki, an occasional boxcar",
  "PC&Y at the Y Interchange: half P&LE, half "+(y<1976?"Penn Central":"Conrail")];
const SI=["Plant tracks are not main track. Off the East Runner Main, GCOR 6.28 applies.",
  "The East Runner Main is main track inside yard limits (GCOR 6.13). No block signals.",
  "Weigh what the switching order says at the yard office scale. Cars cross it at a walk."];

const NevilleRuns={

/* ===================== #105, the ore job ===================== */
j105:{covers:["def","sig","gcor"],pace:4,code:"#105",name:"ore job",year:"1981",dateLine:"a weekday in 1981",start:420,end:930,engine:"#4",units:{"#4":"syard"},
  cement:"Marquette",plants:plants(1981),si:SI,endPlace:"West Yard",
  verdicts:{"Clean shift":"Qualified","Good shift":"Qualified","Marked up":"Not yet","Taken off the job":"Not yet"}, // a new conductor's first shift: one mark or none qualifies
  tieUp:"#105 tied up at {t}.",
  coda:"The new man's trip, with its crew and trainmaster, is the game's own. The ore job was the one men wanted: daylight, Monday to Friday, on the clean end of the plant, and the senior men held it. In the early 1980s its engine was SW9 #4 (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/809168349703602176\" rel=\"noopener\">blog, p.2</a>, <a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/96556993685\" rel=\"noopener\">p.37</a>).",
  build(H){
    const drags=H.rnd(2,3),gang=H.R()<.5,relief=H.R()<.5;
    const work=["Make up a ten-car ore drag on the South Runner"];
    for(let i=1;i<=drags;i++)work.push(`Shove drag ${i} of ${drags} to the car dumper`);
    work.push("Fuel #4 between trips","Tie up in the West Yard by 3:30");
    const steps=[
      H.info("South Yard","On duty, 7:00",`<p>You hired on with the P&amp;OV this month and want your conductor's mark-up. Today is your first shift on #105, the ore job, with the regular daylight crew and SW9 #4. Iron ore for Shenango's blast furnaces comes onto the island over the PC&amp;Y from Scully Yard, and the job shoves it from the West Yard to the Shenango car dumper in ten-car drags.</p><p>The trainmaster has written today's switching orders: ${drags} drags. He rides along and checks you as the work goes on. One mark or none, and he signs you off as a conductor. This is the clean end of the plant, and the senior men hold the job.</p>`,"Go to work"),
      ask(H,Q.conductor,{body:"The engineer has his own way of making up a drag, and the regular conductor has told him to make it up another way. The trainmaster asks you: for the work on the switching order, whose instructions does the crew follow?"}),
      ask(H,Q.before,{title:gang?"The track gang at S1":"The car knocker",body:gang?"The track gang is working at the west end of S1, beside the South Runner. #4 is ready to move, and the trainmaster asks what the engineer does first.":"The car knocker is inspecting hoppers on the next track. #4 is ready to move, and the trainmaster asks what the engineer does first."}),
      H.mv("srun",14,"Ten loads made up on the South Runner"),H.done(0),
      H.ask({sec:"def",src:"GC · Glossary",title:"Engine or train?",body:"The drag is ready: ten loaded hoppers, #4 on the west end shoving east, the brakeman riding the fifth car (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/46501750755\" rel=\"noopener\">blog, p.84</a>). There is no marker on the rear, and you will stay on plant track. The conductor asks you to fill in the card: under GCOR, what is the movement?",
        right:"An engine with cars, not a train",wrong:[["A train, because it has cars"],["An extra train"],["A work train"]],
        why:"GCOR glossary: a train is one or more engines coupled, with or without cars, displaying a marker, and authorized to operate on a main track. An engine is a unit propelled by any form of energy."}),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"Backing up",body:"#4 stands with its cab to the east, coupled to the drag. To shove east toward the dumper, the engine backs up. The conductor asks which whistle signal the engineer sounds before the move.",
        right:"Three short sounds (o o o): when stopped, back up",wrong:[["Two long sounds (— —): release brakes, proceed"],["Two short sounds (o o): acknowledgment"],["One long sound (—): air brakes applied"]],
        why:"GCOR 5.8.2: (5) o o o, when stopped, back up. (3) — — is release brakes and proceed, (4) o o an acknowledgment, (2) — air brakes applied, pressure equalized."}),
      ask(H,Q.speed,{title:"Up to the coke yard switch",body:"You shove the drag along the plant tracks toward the coke yard switch. This is not main track and there are no block signals. The trainmaster asks at what speed."}),
      H.mv("cokelead",10,"Drag 1 at the coke yard switch"),
      ask(H,Q.variable,{body:"The coke yard switch has its bowl painted yellow. The brakeman calls that the drag trailed through it on the last trip and nobody lined it back. The conductor asks you where its points are."}),
      H.mv("dumper",8,"Drag 1 shoved up to the car dumper"),H.done(1),
      H.ask({sec:"def",src:"GC · Glossary",title:"The ore yard",body:"At the dumper the hoppers are turned over on E2, and a car rider takes the empties down the hill in strings, braking by hand (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/87216028880\" rel=\"noopener\">blog, p.39</a>). The tracks they come down to are used for storing cars and making up drags. The trainmaster asks what GCOR calls them.",
        right:"A yard: tracks other than main tracks and sidings, used for making up trains, storing cars and other purposes",wrong:[["Yard limits"],["A siding"],["Main track, since the drags run on it"]],
        why:"GCOR glossary: a yard is a system of tracks, other than main tracks and sidings, used for making up trains, storing cars and other purposes. Yard limits are a portion of main track designated by signs and special instructions or a track bulletin."}),
      H.info("furnace lead","Coffee",`<p>Mid-morning. After a drag to the dumper, around 10:00 or 10:30, the ore job stopped at the millwrights on the furnace lead and brought coffee back for the yard office. A four-cup holder hung on the bulletin board there.</p>`,"Back to work",()=>{H.S.parAdd+=H.addTime(10);H.log("Coffee from the millwrights for the yard office")}),
      H.ask(Object.assign({},Q.foul,{title:"At the fuel track",body:"Between drags #4 goes to South Yard for fuel (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/61429804213\" rel=\"noopener\">blog, p.58</a>). You leave the cut on the lead, and the last hopper stops between the clearance point and the switch points. The conductor asks you what that is."})),
      H.mv("syard",10,"#4 fueled at South Yard"),H.done(drags+1),
      H.mv("srun",8,"Drag 2 made up"),
      ask(H,Q.men,{title:"Men by the coke plant lead",body:"Shoving drag 2, you come up on the track gang working beside the coke plant lead. The conductor asks what the engineer sounds."}),
      H.mv("dumper",16,"Drag 2 at the car dumper"),H.done(2)
    ];
    if(drags===3)steps.push(
      H.mv("srun",14,"Drag 3 made up"),
      H.ask({sec:"sig",src:"GC · 5.8.1",title:"The main crossing",body:"Drag 3 goes over the main crossing, the road crossing by the yard office. The trainmaster asks when the engineer rings the bell.",
        right:"Start at the crossing sign and ring until the crossing is occupied",wrong:[["Only if road traffic is in sight"],["Only on a train, not an engine with cars"],["From the yard office to the dumper, the whole way"]],
        why:"GCOR 5.8.1: ring the bell before moving (except momentary stop-and-start switching), as a warning when necessary, approaching men or equipment, and approaching public crossings, starting at the sign and ringing until the crossing is occupied."}),
      H.mv("dumper",16,"Drag 3 at the car dumper"),H.done(3));
    steps.push(ask(H,Q.clear,{title:"The last empties",body:"The last string of empties comes down and the conductor has you set it on the West Yard track off the ladder. Where must the last car stand?"}),
      H.mv("wyard",12,"Empties set over in the West Yard"));
    if(relief)steps.push(H.info("West Yard","Relief on the footboard",`<p>The second-trick crew comes out early. Their engineer steps up on the footboard and offers to take the last move so your crew can get home a little early. Crews on the P&amp;OV did that for each other: weigh the cars, or take one more drag. The regular conductor nods, and the trainmaster has seen enough of your trip.</p>`,"Take the early quit",()=>{H.S.parAdd+=H.addTime(-8);H.log("Relieved on the footboard: an early quit")}));
    steps.push(H.done(drags+2));
    return {work,steps,end:()=>`#105 tied up at {t}${relief?", an early quit":""}. `+(H.S.marks<=1?"Qualified: the trainmaster marks you up as a conductor.":"Not yet: the trainmaster sends you out for another trip with the crew.")};
  }},

/* ===================== #110, the furnace job ===================== */
j110:{covers:["def","sig","gcor"],pace:3.5,code:"#110",name:"furnace job",year:"1984",dateLine:"January 1984",start:420,end:930,engine:"#6",units:{"#6":"eyard"},
  cement:"Lone Star",plants:plants(1984),si:SI,endPlace:"East Yard",tieUp:"#110 tied up at {t}.",
  coda:"The furnace job worked the east end, which Mark Connolly called a graphite and coke dust area: the two blast furnaces, the pig machine and the coke plant. John Doubt ran it often enough that a caption names it the Furnace Job (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/809168349703602176\" rel=\"noopener\">blog, p.2</a>, <a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/44864748783\" rel=\"noopener\">p.139</a>).",
  build(H){
    const ladles=3,spread=H.R()<.6,cast=H.pick(["9:40","10:10","10:40"]);
    const work=["Furnace coke from the battery to F1","Switch the ladles into the furnace's order","Take three ladles of hot metal out of the ladle house","Pull the two loads at the A pig machine; spot pig iron on E1","Bring the empty pig gons out of the East Yard"];
    const steps=[
      H.info("East Yard","On duty, 7:00",`<p>January 1984, daylight. You are the conductor of #110, the furnace job, with SW9 #6. Your territory is the east end: Shenango's two blast furnaces, A and B, the pig machine at A, the ladle house and the coke battery.</p><p>The trainmaster's orders say B furnace will cast about ${cast}. Before then the furnace needs its coke and its ladles in order.</p>`,"Go to work"),
      H.mv("coke",8,"At the coke battery"),
      H.ask({sec:"def",src:"GC · Glossary",title:"Rail and road",body:"You pull furnace coke from the battery. It goes over the yard office scale before F1 (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45184819646\" rel=\"noopener\">blog, p.130</a>), and on the way it crosses the road at the main crossing, rail and road on the same level. What does GCOR call that?",
        right:"A crossing at grade",wrong:[["A crossover"],["Interlocking limits"],["A whistle quiet zone"]],
        why:"GCOR glossary: crossings at grade are crossings that intersect at the same level. A crossover is a track connection between two adjacent tracks."}),
      H.mv("xing",8),
      H.ask({sec:"sig",src:"GC · 5.8.1",title:"The main crossing",body:"The coke string comes up to the main crossing, the road crossing by the yard office. When does the engineer ring the bell?",
        right:"Start at the crossing sign and ring until the crossing is occupied",wrong:[["Only if road traffic is in sight"],["Only on a train, not an engine with cars"],["Not at all on plant track"]],
        why:"GCOR 5.8.1: ring the bell approaching public crossings, starting at the sign and ringing until the crossing is occupied."}),
      H.mv("scale",4),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"Off the scale",body:"The coke string is on the Toledo scale. You cut away and back off so the weight can be read; the trainmaster has the buzzer going before you are clear (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45908061832\" rel=\"noopener\">blog, p.95</a>). #4 is stopped facing the scale. Which whistle signal before backing away?",
        right:"Three short sounds (o o o): when stopped, back up",wrong:[["Two long sounds (— —)"],["Two short sounds (o o)"],["Four short sounds (o o o o)"]],
        why:"GCOR 5.8.2: (5) o o o, when stopped, back up. (3) — — is release brakes, proceed; (4) o o an acknowledgment; (6) o o o o a request for a signal to be given or repeated."}),
      H.mv("f1",10,"Furnace coke spotted on F1"),
      H.ask({sec:"gcor",src:"GC · 1.47A",title:"Riding the lead hopper",body:"You ride the lead hopper of the coke string up to F1, as the furnace job's conductors did (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45184819646\" rel=\"noopener\">blog, p.130</a>). The weigh slip is in your pocket. Who answers for the coke reaching the furnace with its paperwork?",
        right:"The conductor: freight conductors are responsible for the freight and its documents to destination",wrong:[["The yard clerk who weighed it"],["The engineer"],["The furnace foreman, once it is on F1"]],
        why:"GCOR 1.47A: freight conductors are responsible for the freight carried by their train and for ensuring it is delivered with any accompanying documents to its destination, and they maintain any required records."}),
      H.done(0),
      H.ask({sec:"def",src:"GC · Glossary",title:"From E6 to E4",body:"The ladles are rarely in the order the furnace wants, so you switch them from E6 to E4 (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/46331368911\" rel=\"noopener\">blog, p.91</a>). The move from one track to the other goes through two switches joined by a short track. What is that connection?",
        right:"A crossover",wrong:[["A siding"],["A dual control switch"],["A spring switch"]],
        why:"GCOR glossary: a crossover is a track connection between two adjacent tracks, consisting of two switches, intended to be used primarily for crossing over from one track to the other."}),
      H.mv("eyard",12,"Ladles switched E6 to E4"),H.done(1)
    ];
    if(spread)steps.push(
      H.info("East Yard","E9 has spread",`<p>On E9, the heat track in the East Yard scrap yard, ladles stand until they are very hot. This January the heat has spread the rails (<a href="https://www.tumblr.com/pittsburghohiovalleyrailroad/47021729095" rel="noopener">blog, p.77</a>). The track gang comes out and puts working limits on E9.</p>`),
      ask(H,Q.working,{title:"Working limits on E9",body:"You need one more hot ladle off E9. The track gang's foreman has working limits on the track. How may #6 move inside them?"}));
    steps.push(
      H.mv("ladle",6,"At the ladle house"),
      H.ask({sec:"gcor",src:"GC · 1.47B",title:"Hot metal",body:"You take hot metal out of the ladle house two ladles at a time; with more weight the cut can run on to the quench car at the battery (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/139367141870\" rel=\"noopener\">blog, p.14</a>). Before the move, what must the engineer check with you?",
        right:"Whether any cars need special handling",wrong:[["Only the ladle numbers for the time sheet"],["Nothing: the ladle house sets the weight"],["The weights from the scale"]],
        why:"GCOR 1.47B: the engineer must check with the conductor whether any cars or units need special handling."}),
      H.ask(Object.assign({},Q.speed,{title:"B is still casting",body:`It is past ${cast} and B is still casting. You back toward the rear of the Furnace Runner to wait short of the bumping block, as the crews did (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/139367141870\" rel=\"noopener\">blog, p.14</a>), in graphite dust that hides the block until you are close. At what speed?`})),
      H.mv("bump",14,"B furnace cast; ladles spotted"),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"Air applied",body:"Three ladles are out of the house: one for the foundry, one for the pig machine, one for recast (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/44865298831\" rel=\"noopener\">blog, p.138</a>). You stop with them and the engineer makes an air brake application. Which whistle signal means stopped, air brakes applied, pressure equalized?",
        right:"One long sound (—)",wrong:[["Two long sounds (— —)"],["Two short sounds (o o)"],["A succession of short sounds"]],
        why:"GCOR 5.8.2: (2) —, when stopped, air brakes applied, pressure equalized. (3) — — is release brakes, proceed."}),
      H.mv("gulf",16,"Foundry ladle out by the pig-yard lead"),
      H.ask({sec:"sig",src:"GC · 5.8.2(7)",title:"The Gulf Crossing",body:"Iron for the foundry, at the other end of the island, leaves by the pig-yard lead at the Gulf Crossing. Your move starts a few car lengths from the crossing. No road traffic is approaching or stopped there. Must the crossing signal start 15 seconds before you enter?",
        right:"No: starting less than 1/4 mile away, it may be sounded less than 15 seconds before when no traffic is approaching or stopped",wrong:[["Yes: always 15 to 20 seconds"],["Yes, and from 1/4 mile away"],["No signal is needed at a plant crossing"]],
        why:"GCOR 5.8.2(7): when a movement starts less than 1/4 mile from a crossing, the signal may be sounded less than 15 seconds before the crossing when it is clearly seen traffic is not approaching or stopped at the crossing, or when crossing gates are fully lowered."}),
      H.mv("yint",6,"At the Y Interchange"),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"At the Y Interchange",body:"Empty ladles and gons change roads with the PC&amp;Y here, and you bleed the air off them first (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45668500339\" rel=\"noopener\">blog, p.105</a>). Done, the brakeman signals you ahead. Which whistle signal means release brakes, proceed?",
        right:"Two long sounds (— —)",wrong:[["One long sound (—)"],["Three short sounds (o o o)"],["Long, short (— o)"]],
        why:"GCOR 5.8.2: (3) — —, release brakes, proceed. (2) — is stopped, air brakes applied, pressure equalized."}),
      H.done(2),
      H.mv("pig",18,"At the A furnace pig machine"),
      H.ask({sec:"def",src:"GC · Glossary",title:"The East Runner Main",body:"At A furnace the pig machine drops bars into gondolas two loads at a time. You pull the two loads and keep the safety car clear of the East Runner (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45279964421\" rel=\"noopener\">blog, p.110</a>). The East Runner Main is a track through the plant that must not be occupied without authority or protection. What is it?",
        right:"Main track",wrong:[["A yard track"],["A siding"],["Working limits"]],
        why:"GCOR glossary: main track is a track extending through yards and between stations that must not be occupied without authority or protection."}),
      H.mv("e1",8,"Pig iron spotted on E1 for the barge"),
      ask(H,Q.foul,{title:"On E1's grade",body:"E1 is a steep grade with a lot of weight on it. You leave the pig iron loads there for the barge, but the last car stands between the clearance point and the switch points of E1. What is that?",src:"GC · Glossary"}),
      H.done(3),
      H.mv("eyard",12,"Empty pig gons out of the East Yard"),H.done(4));
    return {work,steps};
  }},

/* ===================== #115, the relief job ===================== */
j115:{covers:["def","sig","yl","gcor"],pace:3.5,code:"#115",name:"relief job",year:"1979",dateLine:"a Saturday in August 1979",start:420,end:930,engine:"#6",units:{"#6":"syard"},
  cement:"Marquette",plants:plants(1979),si:SI,endPlace:"South Yard",tieUp:"#115 tied up at {t}.",
  coda:"Mark Connolly lists the relief job's week: Monday and Tuesday midnight, Wednesday on the second trick, Saturday and Sunday daylight. In August 1979 Larry Obusek had SW9 #6 on it, with Joe Adamcik on the front of the engine, about to roll across the scale (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45196985396\" rel=\"noopener\">blog, p.126</a>).",
  build(H){
    const tanks=H.rnd(2,4),signal=H.R()<.5;
    const work=["Shove one ore drag to the car dumper",`Run around ${tanks} outbound tank cars from the chemical plant`,"Weigh the tank cars and set them out for the PC&Y","Furnace coke to F1"];
    const steps=[
      H.info("South Yard","Saturday, 7:00",`<p>August 1979. #105 and #110 are off on weekends, so #115, the relief job, is the daylight crew today and works east or west as the plant needs. You have SW9 #6.</p><p>No trainmaster is on duty this Saturday. His switching orders were written on Friday.</p>`,"Go to work"),
      H.ask({sec:"yl",src:"YL",title:"Who is in charge?",body:"With no trainmaster or yardmaster on duty, who is generally in charge inside the yard limits?",
        right:"The conductor or switch crew foreman of the first train there",wrong:[["Whoever has the most seniority on the island"],["The PC&Y crew, as the connecting road"],["Nobody; every crew works alone"]],
        why:"Yard Limits guide: inside yard limits the yardmaster or agent is in charge if one is on duty; otherwise generally the conductor or switch crew foreman of the first train there."}),
      H.mv("srun",14,"Ore drag made up"),
      H.ask({sec:"def",src:"GC · Glossary",title:"Who is crew?",body:"The car knocker, the yard clerk and your brakeman are all at South Yard this morning. Which of them is a crew member under GCOR?",
        right:"The brakeman",wrong:[["The car knocker"],["The yard clerk"],["All three"]],
        why:"GCOR glossary: crew members are conductors, assistant conductors, brakemen, engineers, remote control operators, yard engine foremen, switchmen, and yard helpers."}),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"Lost in the dust",body:"Shoving toward the dumper, the engineer loses sight of the brakeman's hand signal in the dust and cannot tell what it was. Which whistle signal asks for it again?",
        right:"Four short sounds (o o o o): request for a signal to be given or repeated",wrong:[["Two short sounds (o o)"],["Three short sounds (o o o)"],["A succession of short sounds"]],
        why:"GCOR 5.8.2: (6) o o o o, request for a signal to be given or repeated. (4) o o is an acknowledgment and (5) o o o is back up."}),
      H.mv("dumper",16,"Ore drag at the dumper"),H.done(0),
      H.mv("chem",14,"At the chemical plant"),
      H.ask({sec:"gcor",src:"GC · 1.47B",title:"Tank cars",body:`${tanks} loaded tank cars from USS Chemicals are going out to the PC&Y. What must the engineer check with the conductor before handling them?`,
        right:"Whether any cars need special handling",wrong:[["Only the car numbers for the time sheet"],["Nothing: that is the conductor's paperwork"],["The weights, before they are weighed"]],
        why:"GCOR 1.47B: the engineer must check with the conductor whether any cars or units need special handling."}),
      H.ask({sec:"def",src:"GC · Glossary",title:"S9",body:"You run around the tank cars on S9, just west of the scale, where outbound tank cars were run around (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/46415908175\" rel=\"noopener\">blog, p.90</a>). Is S9 a siding?",
        right:"No: a siding is connected to the main track, used for meeting or passing trains, and shown in the timetable",wrong:[["Yes: any track used to run around cars is a siding"],["Yes, because it parallels the scale track"],["Only when a train uses it"]],
        why:"GCOR glossary: a siding is a track connected to the main track and used for meeting or passing trains; sidings are shown in the timetable."}),
      H.mv("s9",8,"Tank cars run around on S9"),
      H.done(1),
      signal?H.ask({sec:"gcor",src:"GC · 6.28",title:"The scale is thrown red",body:"You start to roll the tank cars toward the scale. The signal at the scale has been thrown red. What do you do?",
        right:"Stop short of it: the move must be able to stop short of a stop signal",wrong:[["Keep rolling at a walk: it only means weighing is in progress",{min:10,marks:2}],["Sound two shorts and go across"],["Back off and go around by the East Runner"]],
        why:"GCOR 6.28: off main track, move at a speed that allows stopping within half the range of vision short of a train, engine, car, men or equipment fouling the track, stop signal, or derail or switch lined improperly. Mark Connolly thought the scale had been thrown red in the 1979 photo of #6."})
        :H.ask(Object.assign({},Q.speed,{title:"Over the scale",body:"The tank cars go over the Toledo scale at a walk; the weight is read the moment you cut away and back off (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45908061832\" rel=\"noopener\">blog, p.95</a>). The scale track is plant track. At what speed?"})),
      H.mv("scale",8,"Tank cars weighed"),
      H.mv("yint",16,"Tank cars set out for the PC&Y"),
      ask(H,Q.clear,{title:"For the PC&Y",body:"You set the tank cars on the interchange track for the PC&Y. Where must the last car stand?"}),
      H.done(2),
      H.mv("coke",18,"At the coke battery"),
      H.mv("scale",12,"Furnace coke weighed"),
      ask(H,Q.speed,{title:"Up the furnace lead",body:"You take the weighed coke up the furnace lead to F1. No block signals, not main track. At what speed?"}),
      H.mv("f1",12,"Furnace coke spotted on F1"),H.done(3)
    ];
    return {work,steps};
  }},

/* ===================== #205, second trick ===================== */
j205:{covers:["def","sig","yl","gcor"],pace:3,code:"#205",name:"second trick",year:"1987",dateLine:"an evening in 1987",start:960,end:1440,engine:"#3",units:{"#3":"scale"},
  cement:"Lone Star",plants:plants(1987),si:SI,endPlace:"the yard office",tieUp:"#205 tied up at {t}.",
  coda:"Elmer Picard held the second trick as a steady job and came to work in a sport coat and tie. Mark Connolly said he looked like he owned the place when he filled out his time sheet (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/44871790060\" rel=\"noopener\">blog, p.67</a>).",
  build(H){
    const crane=H.R()<.6,boxcar=H.R()<.6;
    const work=["Pull the interchange from the PC&Y at the Y Interchange","Weigh the interchange at the yard office"];
    if(boxcar)work.push("Spot a boxcar at Stucki");
    work.push("Run around the Aristech tank cars on S9","Empty ladles back to the Y Interchange","Tie up by midnight");
    const steps=[
      H.info("the yard office","On duty, 4:00 p.m.",`<p>1987. You are the conductor of #205, the second trick: 4:00 p.m. to midnight, east end and west end as the plant needs. You have switcher #3. On the bulletin board in the yard office are the trainmaster's switching orders for the night, a lantern, the base radio and the track cards.</p>`,"Go to work"),
      H.ask({sec:"gcor",src:"GC · 1.46",title:"The trainmaster's orders",body:"A yardmaster is on duty tonight. Under GCOR, whose instructions do the yard crews follow?",
        right:"The yardmaster's: he directly supervises the yard crews",wrong:[["The conductor's, on everything"],["The PC&Y conductor's at the interchange"],["The engineer's, who runs the engine"]],
        why:"GCOR 1.46: the yardmaster directly supervises yard crews, clerks and others in the yard, and where a yardmaster is on duty, train, engine and yard crews follow the yardmaster's instructions. On the P&OV the trainmaster wrote the switching orders."}),
      H.mv("yint",16,"Interchange pulled from the Y"),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"A lantern in the dusk",body:"The brakeman gives a lantern signal that the engineer understands and there is no whistle signal for it. How does the engineer acknowledge it?",
        right:"Two short sounds (o o)",wrong:[["Two long sounds (— —)"],["One long sound (—)"],["Four short sounds (o o o o)"]],
        why:"GCOR 5.8.2: (4) o o, acknowledgment of any signal not otherwise provided for."}),
      H.mv("scale",16,"Interchange weighed"),H.done(0),H.done(1)
    ];
    if(boxcar)steps.push(H.mv("stucki",14,"Boxcar spotted at Stucki"),
      ask(H,Q.clear,{title:"At Stucki",body:"An occasional boxcar for Stucki. You spot it at the plant. Where must it stand so the next move can pass it?",src:"GC · Glossary"}),H.done(2));
    const k=boxcar?3:2;
    steps.push(
      H.mv("chem",12,"At Aristech"),
      ask(H,Q.before,{title:"The car knocker at Aristech",body:"The car knocker is still working between two of the Aristech tank cars when your engine is ready to couple. What does the engineer do first?"}),
      H.ask({sec:"gcor",src:"GC · 1.47A",title:"A restriction on a car",body:"The car knocker has put a restriction on one of the Aristech tank cars. What must the conductor do with it?",
        right:"Advise the engineer of the restriction",wrong:[["Nothing: the car knocker's tag is enough"],["Leave the car where it stands without telling anyone"],["Tell the PC&Y crew only, when the car is handed over"]],
        why:"GCOR 1.47A: the conductor must advise the engineer and train dispatcher of any restriction placed on equipment being handled."}),
      H.mv("s9",8,"Tank cars run around on S9"),H.done(k),
      H.info("East Runner","Dark on the East Runner","<p>It is dark when you head east along the back channel on the East Runner Main, past the Lone Star cement tower toward the ladle house.</p>"),
      H.ask({sec:"yl",src:"GC · 6.13",title:"No block signals",body:"The East Runner Main is main track inside yard limits, with no block signals. At what speed do you run?",
        right:"Restricted speed: able to stop within half the range of vision, not over 20 MPH",wrong:[["Track speed, since no train is lined up against you"],["Any speed: yard limits need no protection"],["10 MPH, as on a yard track"]],
        why:"GCOR 6.13: within yard limits, all movements at restricted speed unless under a block signal more favorable than Approach. GCOR 6.27: restricted speed allows stopping within half the range of vision, looking out for broken rail, not over 20 MPH."}));
    if(crane)steps.push(H.info("East Runner","A crane on the main",`<p>Your headlight picks up a Shenango track crane, hung up on the East Runner Main with five loads (<a href="https://www.tumblr.com/pittsburghohiovalleyrailroad/65065960371" rel="noopener">blog, p.49</a>). At restricted speed you stop short of it.</p><p>You wait while it is moved.</p>`,"Wait it out",()=>{H.S.parAdd+=H.addTime(25);H.log("Held for the Shenango crane on the East Runner")}));
    steps.push(
      H.mv("ladle",14,"Empty ladles lifted at the house"),
      H.ask({sec:"sig",src:"GC · 5.8.3",title:"The whistle fails",body:"At 10 p.m. #3's whistle fails, and there is no other unit to lead. You still have the main crossing ahead. What now?",
        right:"Continue with the bell ringing continuously, and stop before each public crossing so a crew member can warn traffic",wrong:[["Tie up: an engine may not move without a whistle"],["Continue normally and use the radio at crossings"],["Run through the crossing quickly to keep clear of traffic"]],
        why:"GCOR 5.8.3: if no other unit can lead, continue with the bell ringing continuously and stop before each public crossing so a crew member can warn traffic, unless the gates are fully down or no traffic is approaching or stopped."}),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"Someone on the track",body:"Pulling the empty ladles west in the dark, you see a man walking on the track ahead, not at a crossing. What does the engineer sound?",
        right:"A succession of short sounds",wrong:[["Two long sounds"],["Long, short (— o)"],["Nothing; just ring the bell"]],
        why:"GCOR 5.8.2: (1) a succession of short sounds, persons or livestock on the track other than at crossings, or warning employees of an emergency."}),
      H.mv("yint",22,"Empty ladles set at the Y for the PC&Y"),H.done(k+1),
      H.mv("scale",16,"Back at the yard office"),H.done(k+2));
    return {work,steps};
  }},

/* ===================== #305, midnight ===================== */
j305:{covers:["sig","gcor"],pace:3.2,code:"#305",name:"midnight job",year:"early 1980s",dateLine:"a winter night, early 1980s",start:0,end:420,engine:"#3",units:{"#3":"scale"},
  cement:"Marquette",plants:plants(1981),si:SI,endPlace:"S9",tieUp:"#305 tied up at {t}, its engine on S9 for sand.",
  coda:"The midnight crews finished by spotting the engine on S9 for sand and going home. In a 1980 photo that engine is #3, just west of the scale, with the track gang loading sand by the bucket (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45830819194\" rel=\"noopener\">blog, p.99</a>).",
  build(H){
    const work=["Pull the night's coke from the battery and weigh it","Coke to F1 for the morning","Line the West Yard over C9 for #105's first drag","Put #3 away for the day crew"];
    const steps=[
      H.info("the yard office","On duty, midnight",`<p>It is ten below zero. You are the conductor of #305, the midnight job: midnight to 7:00 a.m., east and west. Switcher #3 is idling outside the yard office with its doors iced.</p>`,"Go to work"),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"Air in the cold",body:"#3 has pumped up the coke string and the brakeman has finished the air test. The engineer is ready to go. Which whistle signal means release brakes, proceed?",
        right:"Two long sounds (— —)",wrong:[["One long sound (—)"],["Three short sounds (o o o)"],["Two short sounds (o o)"]],
        why:"GCOR 5.8.2: (3) — —, release brakes, proceed. (2) — is when stopped, air brakes applied, pressure equalized; (5) o o o is back up; (4) o o an acknowledgment."}),
      H.ask({sec:"sig",src:"GC · 5.8.1",title:"A quick move",body:"You make a string of short stop-and-start moves on the coke plant lead. Must the bell be rung before each one?",
        right:"No: momentary stop-and-start switching is excepted",wrong:[["Yes, before every movement"],["Only between midnight and 6:00"],["Only when the whistle has failed"]],
        why:"GCOR 5.8.1: ring the bell before moving, except momentary stop-and-start switching, as a warning when necessary, approaching men or equipment, and approaching public crossings."}),
      H.mv("coke",14,"Night coke pulled"),
      H.mv("scale",14,"Coke weighed"),H.done(0),
      ask(H,Q.speed,{title:"In the dark",body:"Your headlight lights only a short way into the steam off the quench tower. You take the coke up the furnace lead. What speed?"}),
      H.mv("f1",14,"Coke on F1 for the morning"),H.done(1),
      H.ask({sec:"gcor",src:"GC · 1.47C",title:"Not slowing",body:"Heading for the West Yard, the brakeman has called a switch lined against you ahead. The engineer, tired at 4:00 a.m., is not slowing. You are in the cab. What must you do?",
        right:"Remind him at once and, if he still does not act, stop the movement, with the emergency brake valve if necessary",wrong:[["Nothing: running the engine is the engineer's job"],["Report it to the trainmaster at the end of the shift"],["Wait to see whether he notices in time"]],
        why:"GCOR 1.47C: crew members in the engine compartment communicate restrictions and known conditions in time for the engineer to act, and remind him if proper action is not being taken. When the engineer fails to comply, they must immediately take action to ensure safety, using the emergency brake valve to stop the train if necessary."}),
      H.mv("wyard",18,"At the West Yard"),
      H.ask({sec:"gcor",src:"GC · 6.28",title:"C9 is frozen",body:"C9 will not come over. You and the brakeman both bar on it and the points stop short of the stock rail. May #3 move over it?",
        right:"No: the move must stop short of a switch lined improperly",wrong:[["Yes, slowly, and let the wheels push the points over",{end:true,endText:"#3 went on the ground at the frozen C9 switch."}],["Yes, if the brakeman stands on the lever"],["Yes, at restricted speed"]],
        why:"GCOR 6.28: off main track, move at a speed that allows stopping short of a train, engine, car, men or equipment fouling the track, stop signal, or derail or switch lined improperly."}),
      H.info("West Yard","Ten below","<p>Nobody throws C9 at ten below. In the early 1980s Bill McEwen Sr. told two crewmen who could not: “If I could have thrown that switch you two would have both been up on the road.”</p><p>You report it to the yard office for the track gang and work the other ladder.</p>",
        "Work around it",()=>{H.S.parAdd+=H.addTime(20);H.log("C9 frozen; reported, worked around")}),
      H.done(2),
      H.mv("srun",16),
      ask(H,Q.men,{title:"The track gang at daybreak",body:"Near 6:30 the track gang is out by S1 with buckets for the sand. You come up on them with #3. What does the engineer sound?"}),
      H.ask({sec:"sig",src:"GC · 5.8.1",title:"Onto S9",body:"Last move of the night: #3 onto S9 for sand, where the midnight crews left the engine and went home (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45830819194\" rel=\"noopener\">blog, p.99</a>). The gang is waiting with buckets. When must the bell be rung?",
        right:"Before moving, as a warning when necessary, and approaching men or equipment",wrong:[["Only at public crossings"],["Never on plant track"],["Only if the whistle has failed"]],
        why:"GCOR 5.8.1: ring the bell before moving (except momentary stop-and-start switching), as a warning when necessary, approaching men or equipment, and approaching public crossings."}),
      H.mv("s9",14,"#3 on S9 for sand"),
      H.done(3)
    ];
    return {work,steps};
  }},

/* ===================== EXTRA ===================== */
extra:{covers:["def","sig","gcor"],pace:4,code:"EXTRA",name:"called off the extra board",year:"1988",dateLine:"1988",start:780,end:1260,engine:"#4",units:{"#4":"scale"},
  cement:"Lone Star",plants:plants(1988),si:SI,endPlace:"the yard office",tieUp:"The extra tied up at {t}.",
  coda:"An extra was called when the plant was super busy or the scale was down. Asked in 1988 why railroad employees were not guaranteed 40 hours a week, John Iwanonkiw answered: “Cause we were on the extra board for all those years!” (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/809168349703602176\" rel=\"noopener\">blog, p.2</a>, <a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/60848620277\" rel=\"noopener\">p.62</a>).",
  build(H){
    const why=H.pick(["busy","scale"]);
    const work=why==="scale"?["Water #4 at the scale house","Hold the cars for weighing on S9 until the scale is back","Extra ore drag to the dumper","Weigh the held cars when the scale returns"]
      :["Water #4 at the scale house","Extra ore drag to the dumper","Extra furnace coke to F1","Empty pig gons out of the East Yard"];
    const steps=[
      H.info("the yard office","The call, 1:00 p.m.",`<p>1988. You have been on the extra board for weeks, third out most of the time. The phone rings: ${why==="scale"?"the scale is down":"the plant is super busy"}, and the trainmaster wants an extra. You report to the yard office for engine #4.</p>`,"Take the call"),
      H.info("the scale house","Water, the hard way","<p>#4 is low on water. In 1988 Scott Morrison, who was usually third out, added water to #4 the hard way at the scale house, by hand. You add water to #4 by hand.</p>","Done",()=>{H.S.parAdd+=H.addTime(10);H.log("Water added to #4 by hand at the scale house")}),
      H.done(0),
      H.ask({sec:"gcor",src:"GC · 1.47B",title:"An engineer off the board",body:"Your engineer has not run #4 in a month. Who is responsible for operating the engine safely and efficiently?",
        right:"The engineer; the crew obey his instructions about operating it",wrong:[["The conductor, who supervises the job"],["The trainmaster, who called the extra"],["Whoever is senior in the cab"]],
        why:"GCOR 1.47B: the engineer is responsible for safely and efficiently operating the engine, and the crew obey the engineer's instructions about operating it."}),
      H.ask({sec:"def",src:"GC · Glossary",title:"New to the east end",body:"Your engineer came over from another road and has never worked the east end. The trainmaster sends a regular man to ride with him and show him the tracks. Under GCOR, what is that man?",
        right:"A pilot",wrong:[["A flagman"],["A student engineer"],["A foreman"]],
        why:"GCOR glossary: a pilot is an employee assigned to a train to assist an engineer or conductor who is unfamiliar with the rules or the portion of railroad the train will operate on."})
    ];
    if(why==="scale")steps.push(
      H.info("the scale house","The scale is down","<p>The scale men are working on the Toledo scale and hold the scale track. Today's order is to hold the cars that need weighing on S9 until it is back.</p>"),
      ask(H,Q.working,{title:"The scale track",body:"The scale men hold working limits on the scale track. You need to cross it to reach S9. How may you move inside their limits?"}),
      H.mv("s9",8,"Cars for weighing held on S9"),H.done(1));
    steps.push(H.mv("srun",14,"Extra drag made up"),
      ask(H,Q.men,{title:"The gandydancers",body:"Shoving the extra drag past the track gang shed by S1, the gang is out on the next track. What does the engineer sound?"}),
      H.mv("dumper",18,"Extra drag at the dumper"),H.done(why==="scale"?2:1));
    if(why==="scale")steps.push(
      H.wait(40,"The scale is back"),
      H.mv("scale",16,"Held cars weighed"),
      H.ask({sec:"gcor",src:"GC · 1.46",title:"Catching up",body:"The scale is back and the held cars go across. The yard clerks and the trainmaster do the weighing at the beam (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45908061832\" rel=\"noopener\">blog, p.95</a>). Where a yardmaster is on duty, who directly supervises the clerks?",
        right:"The yardmaster",wrong:[["The conductor of the extra"],["The engineer"],["The car knocker"]],
        why:"GCOR 1.46: the yardmaster directly supervises yard crews, clerks and others in the yard, and is responsible for prompt movement of cars and proper make-up of trains."}),
      ask(H,Q.foul,{title:"Back on S9",body:"You shove the weighed cars back onto S9 and the last one stops between the clearance point and the switch points. What is it now?"}),H.done(3));
    else steps.push(
      H.mv("coke",14),H.mv("scale",12,"Extra coke weighed"),
      ask(H,Q.variable,{body:"Going up the furnace lead you trail through a switch with a yellow bowl. Where are its points after the cut has passed?"}),
      H.mv("f1",12,"Extra coke on F1"),H.done(2),
      H.mv("eyard",14,"At the East Yard, near West View Water"),
      ask(H,Q.clear,{title:"Pig gons",body:"You pull the empty pig gons and leave the rest of the East Yard track clear for the next move. Where must the last car you leave stand?"}),
      H.mv("pig",12,"Empty gons to the pig machine"),H.done(3));
    return {work,steps};
  }},

/* ===================== South Yard: the yardmaster ===================== */
ym:{covers:["def","sig","yl","gcor"],pace:3,code:"YM",name:"yardmaster at South Yard",year:"1990",dateLine:"early December 1990",start:420,end:930,engine:"YM",units:{"YM":"scale","#4":"wyard","#6":"eyard"},
  cement:"Lone Star",plants:plants(1990),foundryClosed:true,si:["You are the yardmaster in the yard office by South Yard: the switching orders, the weigh and the yard are yours.",SI[0],SI[1]],
  endPlace:"the yard office",tieUp:"The day's work at South Yard was done at {t}.",
  coda:"B furnace's last casts came in December 1990, when the <i>Post-Gazette</i> expected it to run dry on the 5th or 6th, and by that report the foundry had closed on 30 November, though veterans remember January 1990. After that the east end was a coke plant (<a href=\"../library/pittsburgh-ohio-valley-railway.html\">the P&amp;OV page</a>).",
  build(H){
    const lad=H.R()<.5;
    const work=["Give #4 (#105) and #6 (#110) their orders","Weigh #4's coke and the scrap loads","Spot gons for the scrap at A furnace","Take the PC&Y interchange","Keep the leads clear of fouled cars"];
    const moveU=(u,to,min,note)=>H.mv(to,min,note,u);
    const steps=[
      H.info("the yard office","7:00, the yard office",`<p>Early December 1990. You are the yardmaster at South Yard. The yard office: a Toledo scale, a lantern, the base radio, phones, track cards, a hardhat, and a horseshoe above the door. “Yep, that's a yard office alright.”</p><p>A furnace is being cut up for scrap. B is running its last days. #105 has SW9 #4 in the West Yard; #110 has SW9 #6 in the East Yard.</p>`,"Open the day"),
      H.ask({sec:"gcor",src:"GC · 1.46",title:"Your job",body:"What does a yardmaster answer for?",
        right:"Prompt movement of cars and proper make-up of trains, supervising the yard crews and clerks",wrong:[["Running the engines when the crews are short"],["Inspecting and repairing cars"],["Authorizing trains on the PC&Y"]],
        why:"GCOR 1.46: the yardmaster directly supervises yard crews, clerks and others in the yard, and is responsible for prompt movement of cars and proper make-up of trains."}),
      H.done(0),
      H.ask({sec:"def",src:"GC · Glossary",title:"Scrap at A furnace",body:"A furnace is coming down. You have #110 spot gons on the old pig-iron holding track beside the East Runner for the scrap (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/61428754567\" rel=\"noopener\">blog, p.60</a>). The cutting crew's boss is in charge of the work. What does GCOR call him?",
        right:"The foreman: the employee in charge of work",wrong:[["The conductor"],["The flagman"],["The pilot"]],
        why:"GCOR glossary: a conductor is the crew member in charge of a train or yard crew; a foreman is the employee in charge of work."}),
      moveU("#6","pig",20,"#6: scrap gons spotted at A furnace"),H.done(2)
    ];
    if(lad)steps.push(H.ask(Object.assign({},Q.clear,{title:"B's last casts",body:"B casts this morning and the ladles are out of order again, so #110 switches them from E6 to E4 (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/46331368911\" rel=\"noopener\">blog, p.91</a>). Where must #110 leave the last ladle on E4?"})),
      moveU("#6","ladle",14,"#6: ladles switched E6 to E4"));
    steps.push(
      H.info("the yard office","No foundry ladle","<p>The Shenango foundry closed on 30 November, by the <i>Post-Gazette</i>'s report. No ladle goes to the other end of the island today.</p>"),
      moveU("#4","coke",22,"#4: coke pulled at the battery"),
      moveU("#4","scale",12,"#4 on the scale"),
      H.ask({sec:"sig",src:"GC · 5.8.2",title:"At the beam",body:"#4's coke string is on the scale. The weight comes up as soon as the crew cuts away and backs off (<a href=\"https://www.tumblr.com/pittsburghohiovalleyrailroad/45908061832\" rel=\"noopener\">blog, p.95</a>). As the cut comes off, #4's engineer loses the brakeman's hand signal. Which whistle signal does he sound to have it given again?",
        right:"Four short sounds (o o o o)",wrong:[["Two short sounds (o o)"],["Three short sounds (o o o)"],["One long sound (—)"]],
        why:"GCOR 5.8.2: (6) o o o o, request for a signal to be given or repeated."}),
      H.done(1),
      H.ask({sec:"gcor",src:"GC · 1.47A",title:"A bad hopper",body:"The car knocker restricts one hopper in #4's string: it must not go up the dumper. Who must tell #4's engineer?",
        right:"The conductor: he must advise the engineer of any restriction on equipment being handled",wrong:[["Nobody; the tag on the car is enough"],["The PC&Y, when the car is interchanged"],["The engineer finds out at the dumper"]],
        why:"GCOR 1.47A: the conductor must advise the engineer and train dispatcher of any restriction placed on equipment being handled."}),
      moveU("#4","f1",14,"#4: coke on F1"),
      H.mv("yint",0,null,"PC&Y"), // the transfer on the map, coming off the bridge to the Y Interchange
      H.info("the yard office","The PC&Y is coming","<p>The radio: the PC&amp;Y transfer is coming onto the island with ore from Scully Yard. From the Y Interchange it runs the main track, inside yard limits.</p>"),
      H.ask({sec:"yl",src:"GC · 6.13",title:"Who gives way?",body:"#6 wants to use the same main track to bring scrap loads west while the PC&Y transfer, a train, approaches. Inside yard limits, who gives way?",
        right:"#6: engines give way to trains as they approach",wrong:[["The PC&Y transfer, since it is a guest on the island"],["Whoever got there first"],["Neither: inside yard limits nobody gives way"]],
        why:"GCOR 6.13: trains and engines may use the main track without protecting against other trains or engines, but engines give way to trains as they approach and must not delay passenger trains."}),
      H.wait(18,"PC&Y transfer in at the Y Interchange"),H.done(3),
      H.ask({sec:"def",src:"GC · Glossary",title:"Engine or train?",body:"The PC&Y transfer displays a marker and is authorized on the main track. #4 with its cut of hoppers displays none. Under GCOR, what is #4 with its cut?",
        right:"An engine with cars, not a train",wrong:[["A train, since it has cars"],["An extra train"],["A work train"]],
        why:"GCOR glossary: a train is one or more engines coupled, with or without cars, displaying a marker, and authorized to operate on a main track. An engine is a unit propelled by any form of energy."}),
      ()=>{delete H.S.units["PC&Y"];H.renderStatus();H.next()}, // the transfer goes off the map
      moveU("#6","eyard",18,"#6: scrap loads to the East Yard"),
      ask(H,Q.foul,{title:"The East Yard lead",body:"#6 has left the last scrap load short: its end stands between the clearance point and the switch points. What do you call that, before you tell #6 to shove it in?"}),
      moveU("#6","scale",16,"#6: scrap loads weighed"),H.done(4),
      ask(H,Q.working,{title:"The track gang at C9",body:"The track gang has working limits at C9 for the afternoon. #4 needs to get through to the West Yard. How may it move inside the limits?"}),
      moveU("#4","wyard",16,"#4 tied up in the West Yard")
    );
    return {work,steps};
  }}
};
window.NevilleRuns=NevilleRuns;
})();
