"""Edit scout/leads.json (schema lead_cards_v1) for the daily list. python build_leads.py   then run: python3 scout/check_leads.py scout/leads.json"""
import json, copy
P = '/home/syndicate-dev/scout/leads.json'; TODAY = '2027-01-02'
doc = json.load(open(P)); L = {l['id']: l for l in doc['leads']}
def upd(i, **kw):
    for k, v in kw.items():
        if k == 'record': L[i]['record'].update(v)
        else: L[i][k] = v
    L[i]['updated'] = TODAY
PR = 'prices a book showed about 45 seconds after the trigger'
upd('nfl-q4-under-24', record=dict(text="2021-24: 79 games, +21.7% (90% range +5.1% to +38.4%), two of four seasons about 0; 2025: 26 games, +50.3%. Lead, not proven. Prices are what the median-line US book showed about 45 seconds after the trigger; Fanatics did not list NFL totals before 2025 (in 2025 Fanatics was +1.9% on 86 games at all leads).", book="median-line US book (Fanatics only exists in 2025)"),
    plain="Why it should work: the books keep leaving 11-12 points for the last quarter, and these games score 8-11. Not proven: a paper record is running on games after January 1 (about 4 games by the end of this season, so the 40-game read is next season). The 17-23 point lead does NOT work (2021-24: 217 games, -2.1%; 2025: 64 games, -18.8%).", old_prices=PR)
upd('nba-under-half-lead', record=dict(text="Big halftime lead (15+): 12 games, the under +43.4% (90% range +10% to +77%); slow first half: 8 games, the under +66%. Far too few games (only about 1 NBA game in 9 has fresh quotes at halftime). The same idea in men's college lost: 192 games, -10.9%.", short="12 games, +43%, too few", book="median-line US book"),
    caveat="too few games", old_prices=PR,
    plain="Why it might work: after a big halftime lead the starters sit and the clock runs, the same reason the college blowout under works. Too few games to say anything; a forward watch counts only games after January 2 and is read at 40 games per cell (about 4 to 6 weeks).")
upd('nfl-first-turnover-over', record=dict(text="2026: first turnover, total over, 18 games, +34%; too few games. A paid past season exists (2025, 250 games) but it is not bought.", short="18 games, +34%, too few", book="median-line US book"), old_prices=PR)
upd('soccer-red-card-over', record=dict(text="23 games, +6.2% (range crosses 0), too few games. Early goal, over: dropped (47 games, -3.2%).", short="23 games, +6.2%, too few", book="median-line book among all books (soccer has almost no US books in the list)"), old_prices=PR)
upd('nfl-qb-leaves-second-half', record=dict(text="A rough read of the drives for 5 NFL seasons (1,384 games) found 10 games where the starting quarterback stopped throwing and another passer took over; 3 of them before the fourth quarter in a close game. It is a floor (the name reader misses some), and there is no live total for those moments in our data.", short="10 exits in 1,384 games, too few", book="not applicable"), caveat="too few games")
upd('nfl-weather-pregame-total', record=dict(text="2026 season, outdoor games with weather: 127. Wind 15+ mph 1 game, 25 F or colder 0 games, any rain 33 games; gusts 25+ mph 19 games. Too few to test. The weather source was checked against three published games (wind reads 10-15% low, cold about 5 F warm). Two past seasons of pregame totals would be needed for 40 games in a cell.", short="1 windy game of 127, too few", book="not applicable"))
upd('first-game-back', record=dict(text="Men's games where a team had 7+ days off: 67 games, over +0.6%, under -8.0% (ranges cross 0); women's 15 games, too few. The file ends December 29, so the return-from-break games are barely in it; repeat on January games.", short="67 games, nothing found", book="median-line US book"), caveat="nothing found yet", old_prices="pregame price 10 minutes before tip")
upd('second-meeting', record=dict(text="Second meetings within 35 days: 24 men's and 6 women's games, and only 3 and 0 have a pregame line for both meetings. Too few; January and February will have many.", short="24 men's, 6 women's games, too few", book="not applicable"))
upd('nhl-late-one-goal', record=dict(text="Not run: the NHL live clock in our file counts up in some rows and down in others, so the last 4 minutes cannot be found. It needs the ESPN play clock first.", short="not run, clock unreliable", book="not applicable"))
def add(**kw):
    kw.setdefault('updated', TODAY); kw.setdefault('tried', 520); kw.setdefault('tried_about', True); L[kw['id']] = kw
def watch(id, sport, title, bet, plain, text, short, book, caveat, **kw):
    add(id=id, sport=sport, title=title, bet=bet, stage='watch', plain=plain, record=dict(text=text, short=short, book=book), caveat=caveat, **kw)
def drop(id, sport, title, why, short):
    add(id=id, sport=sport, title=title, bet=title, stage='dropped', plain=why, dropped_why=why, record=dict(text=why, short=short, book='not applicable'))
watch('women-halftime-lead-under', 'ncaaw', "Women's college under after a big halftime lead", "Under the total, women's second half, halftime lead 15+",
    "Why it might work: the same reason as the blowout under, the leader rests starters and runs the clock. Not proven: the range crosses 0 and only earlier games have been looked at.",
    "Earlier games (Nov-Dec), 43 games: the under +18.9% (90% range -3.4% to +44.5%). Only 43 games have 2 or more fresh books; later games have not been opened.", "43 games, +18.9%, too few", "median-line book, 2+ books", "too few games", old_prices=PR)
watch('cfb-ranked-late-over', 'ncaaf', "College football ranked games, late over", "Over the total late in games with a ranked team",
    "Why it might work: ranked teams have the better offenses, and late drives and trailing teams hurry. Not proven: every range crosses 0; a paper record runs on games after January 1.",
    "Earlier games: third quarter +5%, fourth quarter +11%, last 5 minutes +20%, all ranges cross 0.", "+5% to +20%, ranges cross 0", "median-line US book", "not proven", old_prices=PR)
watch('overtime-totals', 'ncaamb', "College overtime totals", "Over or under the overtime total",
    "Why it might work: overtime is 5 minutes at a known pace; the book's line may lag the game state. Cannot be tested: books stop updating lines in overtime.",
    "Only 1 men's game has a fresh quote in overtime; no women's.", "1 game, cannot test", "not applicable", "cannot test")
watch('nfl-week18-rested-starters', 'nfl', "NFL week 18, teams resting starters", "Side and total when a starting quarterback or several starters sit",
    "Why it might work: teams with nothing to play for rest starters, the inactive list comes about 90 minutes before kickoff, and the line may move late or not enough. Not tested: two Saturday games today are the first forward games; past final weeks can be read from drives (who stopped playing) with the closing lines we hold (2022: 284 games, 2025: 108 games).",
    "Not tested yet; too few games so far.", "not tested, too few games", "not applicable", "not tested", old_prices="not applicable")
watch('altitude-second-half', 'nba', "Altitude home games, second half", "Home side or under after a visiting team's second-half fade at Denver or Utah",
    "Why it might work: visiting teams tire in thin air, so the second half should favour the home side more than the halftime line says. Tested on saved games (see below); NBA has only about 30 Denver and Utah home games; college (Wyoming, Air Force, Colorado) can be added from the same files.",
    "Tested on train games, too few: NBA 21 altitude games with live quotes (home side +3.3%, range -34.6% to +40.7%); college 71 games (home +2.7%, range -14.0% to +22.4%); sea-level home courts 291 and 1,539 games for comparison, no edge.", "NBA 21 games, college 71; range crosses 0", "not applicable", "not tested", old_prices="not applicable")
watch('cold-shooting-regression', 'ncaamb', "College cold shooting in the first 10 minutes", "Over the live total when both teams shoot 20% or worse from three early",
    "Why it might work: a team that starts 3-for-16 from three is not a bad shooting team, it regresses, yet the live line follows the low score. Tested with free shot-by-shot plays for 2,868 men's games joined to the live totals we hold.",
    "First 10 minutes, 12+ threes: cold (20% or worse) only 13 games with live quotes, over -11.9%; hot (45%+) 28 games, under -26.0%. Too few to judge; later games not opened.", "13 cold, 28 hot games; too few", "not applicable", "no edge so far", old_prices="not applicable")
watch('crew-foul-live-total', 'ncaamb', "Officials' foul rate and the live second-half total", "Over or under the live second-half total by crew foul rate and first-half fouls",
    "Why it might work: a crew that calls many fouls adds free throws late, and the live line only sees the first half's points. Not started: it waits for the missing-data thread's test of crews against the closing total, so it does not repeat that test.",
    "Not started; crews for 1,782 men's games are held, not yet used for live lines.", "not started", "not applicable", "not tested", old_prices="not applicable")
drop('nfl-q4-under-17-23', 'nfl', "NFL fourth-quarter under, 17-23 point lead", "The 17-23 point lead loses: 2021-24, 217 games, -2.1%; 2025, 64 games, -18.8%. Only the 24+ lead shows anything.", "217 games, -2.1%")
drop('cfb-q4-under-big-lead', 'ncaaf', "College football fourth-quarter under, big lead", "Lead 17-23 lost 9.4% on 85 games; lead 24+ made 9.6% on 71 games but the range crosses 0; lead 10-16 lost 3.7%.", "17-23: -9.4%, 85 games")
drop('nba-back-to-back-under', 'nba', "NBA road back-to-back pregame total under", "19 games, -8.6% (the control side was +8.2%), so it does not work.", "19 games, -8.6%")
drop('nba-pregame-props', 'nba', "NBA pregame props, favourite and underdog by 6+", "Five prop ideas all lost: -7.2% to -0.2% on 129 to 263 games each; the later games were not opened.", "-7.2% to -0.2%")
drop('nba-foul-trouble-under', 'nba', "NBA live foul trouble, points under", "Earlier games +18.6% on 158, later games -2.9% on 80, so it did not hold.", "+18.6% then -2.9%")
drop('nhl-saves-over', 'nhl', "NHL saves over for the underdog goalie", "62 games, -8.1% (the control was -2.7% on 72 games).", "62 games, -8.1%")
drop('nba-teammate-out', 'nba', "NBA teammate out, player props", "Points -12%, rebounds -25% (range -46% to -4%), assists -6%, on 57 to 58 games each.", "-12% to -25%")
drop('soccer-early-goal-over', 'soccer', "Soccer early goal, over", "47 games, -3.2%.", "47 games, -3.2%")
drop('soccer-late-game-goal-diff', 'soccer', "Soccer late game by goal difference", "After the 75th minute, by goal difference 0, 1, 2+: over +3.5%, -7.2%, -8.1% on 174, 279, 220 games; every range crosses 0 and the book's line is within 0.1 goals of the final.", "174-279 games, nothing")
drop('college-foul-heavy-half', 'ncaamb', "College foul-heavy first half, over", "Earlier men's games -2.6% on 461, later games -4.5% on 86.", "461 games, -2.6%")
drop('college-fav-trailing-half', 'ncaamb', "College favourite trailing at the half, live spread", "Men's favourite by 7+ trailing at the half: +0.2% on 88 games; the underdog -8.3%.", "88 games, +0.2%")
drop('college-early-pace', 'ncaamb', "College early pace, live total", "After 8 minutes a fast pace (10 games) or slow pace (39 games, under +5.9%) gives nothing; the middle-pace under lost 19.8% on 113 games.", "39 games, +5.9%")
drop('college-tempo-clash', 'ncaamb', "College two fast teams, pregame over", "Earlier games +16.8% on 156 (range +4.6% to +28.4%) but later games -9.1% on 40, so it did not hold; slow teams under: +2.1% earlier, +10.1% later on 69 (range crosses 0).", "+16.8% then -9.1%")
drop('cfb-live-situations', 'ncaaf', "College football live situations, 100 cells", "One of 100 cells had a range above 0 on earlier games (lead 0-3 early in the third quarter, over, +15.6% on 110 games) and it has 10 games later.", "1 of 100 cells")
drop('football-fav-trailing-live-spread', 'ncaaf', "Football favourite trailing, live spread", "20 cells in college football and the NFL; nothing above 0 (best: last 5 minutes +28%, range -3% to +59% on 76 games).", "20 cells, none above 0")
drop('book-shares-halftime-errors', 'ncaamb', "Book shares our halftime errors", "Men's slow-game halftime line is 1.1 points LOW (our model was 3 high), and the under lost 11.8% on 332 games; women's fast-game line is 2.8 HIGH on 21 games, not low.", "332 games, -11.8%")
drop('college-close-ft-rate', 'ncaamb', "College close late games by free-throw rate or fouling", "Low free-throw rate under was +21.6% on 94 earlier games but -28.3% on 30 later games; fouling trailing team and foul-heavy half also gave nothing.", "+21.6% then -28%")
order = [x for x in L if L[x]['stage'] != 'dropped'] + [x for x in L if L[x]['stage'] == 'dropped']
doc['leads'] = [L[i] for i in order]; doc['updated'] = TODAY
doc['dropped_count'] = sum(1 for l in doc['leads'] if l['stage'] == 'dropped'); doc['dropped_span'] = 'since December 30'
doc['source'] = 'leads_2027-01-02 (edges thread) and blowout_records_v2c_20270102'
doc['fits'] = [
 dict(lead='men-blowout-under', league='ncaamb', game_id='401918105', state='later', why="Syracuse (home) is the favorite at -16.5 over Georgia Tech, 11:00 AM CT; DraftKings -16.5, Fanatics -16.5. A 20-point lead is plausible"),
 dict(lead='men-blowout-under', league='ncaamb', game_id='401918100', state='later', why="Duke (home) is the favorite at -16.5 over California, 1:15 PM CT; DraftKings -16.5, Fanatics -17.0 (12 books carry it)"),
 dict(lead='men-blowout-under', league='ncaamb', game_id='401921292', state='later', why="American (home) is the favorite at -15.5 over Holy Cross, 1:00 PM CT; DraftKings -15.5, Fanatics -16.0"),
 dict(lead='men-blowout-under', league='ncaamb', game_id='401925719', state='later', why="Bethune-Cookman (away) is the favorite at -15.5 over Florida A&M, 2:30 PM CT; DraftKings -15.5, Fanatics -15.5"),
 dict(lead='men-blowout-under', league='ncaamb', game_id='401924917', state='later', why="UNLV (home) is the favorite over North Dakota, 7:00 PM CT; DraftKings -16.5, Fanatics -16.0"),
 dict(lead='nba-under-half-lead', league='nba', game_id='401910249', state='later', why="Phoenix (home) is the favorite at -13.5 over Sacramento, 8:00 PM CT; DraftKings -13.5, Fanatics -13.0"),
 dict(lead='nba-under-half-lead', league='nba', game_id='401910247', state='later', why="Oklahoma City (home) is the favorite at -11.5 over Utah, 7:00 PM CT (DraftKings)"),
 dict(lead='nfl-q4-under-24', league='nfl', game_id='401873160', state='later', why="Jacksonville (home) is the favorite at -6.5 over Washington, 3:30 PM CT (DraftKings); a 24-point lead is rare (about 1 game in 11)"),
 dict(lead='nfl-q4-under-24', league='nfl', game_id='401873158', state='later', why="Kansas City (away) is the favorite at -7 over the Chargers, 7:00 PM CT (DraftKings); a 24-point lead is rare (about 1 game in 11)"),
 dict(lead='nfl-week18-rested-starters', league='nfl', game_id='401873160', state='later', why="Jacksonville has the 3 seed and Washington needs a win to stay alive, so no one is expected to rest; no resting starter reported. Check the inactive list about 90 minutes before the 3:30 PM CT kickoff"),
 dict(lead='nfl-week18-rested-starters', league='nfl', game_id='401873158', state='later', why="Kansas City (10-5) clinches a playoff spot with a win and the Chargers are out at 3-12, so no one is expected to rest; no resting starter reported. Check the inactive list about 90 minutes before the 7:00 PM CT kickoff"),
 dict(lead='altitude-second-half', league='nba', game_id='401910242', state='later', why="Knicks at Denver, 4:00 PM CT: visitors at altitude"),
]
json.dump(doc, open(P, 'w'), indent=1); print(len(doc['leads']), 'leads', doc['dropped_count'], 'dropped')
