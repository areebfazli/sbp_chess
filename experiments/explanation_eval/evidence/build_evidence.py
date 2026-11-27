"""Deterministic board checks and fixed-node Stockfish evidence. No API calls."""
import csv
import hashlib
import json
from pathlib import Path
import platform
import time
import chess
import os
import re
import select
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[1]  # experiments/explanation_eval (was chessgpt-verification)
ENGINE=os.environ.get('STOCKFISH_PATH') or shutil.which('stockfish') or 'stockfish'
NODES=200000


def material(b):
    return {name:{chess.piece_name(t):len(b.pieces(t,color)) for t in range(1,7)}
            for name,color in [('white',chess.WHITE),('black',chess.BLACK)]}


def snapshot(b):
    pieces={chess.square_name(s):p.symbol() for s,p in sorted(b.piece_map().items())}
    attacks={chess.square_name(s):[chess.square_name(t) for t in b.attacks(s)] for s in sorted(b.piece_map())}
    queens={chess.square_name(s):[chess.square_name(t) for t in b.attackers(chess.BLACK,s)] for s in b.pieces(chess.QUEEN,chess.WHITE)}
    rooks=list(b.pieces(chess.ROOK,chess.WHITE))
    connected=len(rooks)==2 and rooks[1] in b.attacks(rooks[0])
    undefended=[]
    for s,p in b.piece_map().items():
        enemy=list(b.attackers(not p.color,s));friends=list(b.attackers(p.color,s))
        if enemy and not friends:
            undefended.append({'piece':p.symbol(),'square':chess.square_name(s),'attackers':[chess.square_name(x) for x in enemy]})
    return {'fen':b.fen(),'valid_board':b.is_valid(),'turn':'white' if b.turn else 'black',
        'pieces':pieces,'legal_moves_san':[b.san(m) for m in b.legal_moves],
        'attacks_by_piece_square':attacks,'white_queen_attackers':queens,
        'white_rooks_connected':connected,'undefended_attacked_pieces':undefended,
        'castling_rights':b.castling_xfen(),'king_locations':{name:chess.square_name(b.king(c)) for name,c in [('white',True),('black',False)]},
        'material':material(b),'check':b.is_check(),'checkmate':b.is_checkmate()}


def line_check(b,moves):
    x=b.copy();steps=[]
    for requested in moves:
        try:m=x.parse_san(requested)
        except ValueError:
            return {'requested':moves,'steps':steps,'first_illegal':requested,'complete_legal_line':False,'final':snapshot(x)}
        canonical=x.san(m);x.push(m)
        steps.append({'requested':requested,'canonical_san':canonical,'uci':m.uci(),'suffix_or_notation_differs':requested!=canonical})
    return {'requested':moves,'steps':steps,'complete_legal_line':True,'final':snapshot(x)}


class UCI:
    def __init__(self):
        self.process=subprocess.Popen([ENGINE],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        self.buffer=b''
        self.log=(ROOT/'evidence/original/uci.log').open('w')
        self.send('uci')
        lines=self.until('uciok')
        self.id={line.split(' ',2)[1]:line.split(' ',2)[2] for line in lines if line.startswith('id ')}
    def send(self,command):
        self.log.write('> '+command+'\n');self.log.flush()
        self.process.stdin.write((command+'\n').encode());self.process.stdin.flush()
    def until(self,prefix):
        lines=[];deadline=time.monotonic()+45
        while True:
            while b'\n' not in self.buffer:
                remaining=deadline-time.monotonic()
                if remaining<=0 or not select.select([self.process.stdout],[],[],remaining)[0]:
                    raise TimeoutError('Stockfish response timeout')
                data=os.read(self.process.stdout.fileno(),65536)
                if not data:raise RuntimeError('Stockfish exited')
                self.buffer+=data
            raw,self.buffer=self.buffer.split(b'\n',1)
            line=raw.decode(errors='replace').strip();lines.append(line)
            self.log.write('< '+line+'\n');self.log.flush()
            if line.startswith(prefix):return lines
    def configure(self,options):
        for key,value in options.items():self.send('setoption name '+key+(' value '+str(value) if value is not None else ''))
        self.send('isready');self.until('readyok')
    def quit(self):
        self.send('quit')
        try:self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
        self.log.close()


def analyse(engine,b,multipv=1):
    engine.configure({'Clear Hash':None,'MultiPV':multipv})
    engine.send('position fen '+b.fen())
    engine.send('go nodes '+str(NODES))
    lines=engine.until('bestmove')
    latest={}
    for line in lines:
        if not line.startswith('info depth ') or ' pv ' not in line or ' score ' not in line:continue
        if 'lowerbound' in line or 'upperbound' in line:continue
        def number(key,default=None):
            match=re.search(r'\b'+key+r' (-?\d+)',line)
            return int(match.group(1)) if match else default
        score=re.search(r'score (cp|mate) (-?\d+)',line)
        if not score:continue
        x=b.copy();sans=[];moves=line.split(' pv ',1)[1].split()
        for uci in moves:
            move=chess.Move.from_uci(uci);assert move in x.legal_moves
            sans.append(x.san(move));x.push(move)
        value=int(score.group(2))*(1 if b.turn else -1)
        latest[number('multipv',1)]={'centipawns_white':value if score.group(1)=='cp' else None,
            'mate_moves_white':value if score.group(1)=='mate' else None,
            'depth':number('depth'),'seldepth':number('seldepth'),'nodes':number('nodes'),
            'time_seconds':number('time',0)/1000,'pv_san':sans,'pv_uci':moves,
            'score_bound':'lowerbound' if 'lowerbound' in line else 'upperbound' if 'upperbound' in line else 'exact_search_score',
            'material_at_pv_end':material(x),'pv_final_fen':x.fen(),'pv_ends_in_checkmate':x.is_checkmate()}
    if not latest:raise RuntimeError('No Stockfish score/PV')
    return [latest[k] for k in sorted(latest)]


def main():
    if (ROOT/'evidence/original/engine_evidence.json').exists():
        raise SystemExit('Existing evidence is immutable. Use an empty directory for a fresh run.')
    allrows={r['Test ID']:r for r in csv.DictReader((ROOT/'cases/thesis_results_appendix.csv').open())}
    ids=[r['Test ID'] for r in csv.DictReader((ROOT/'cases/evaluation_scores_final_regenerated.csv').open())]
    cache={};cases=[]
    engine=UCI()
    try:
        engine.configure({'Threads':1,'Hash':64})
        metadata={**engine.id,'binary':ENGINE,'binary_sha256':hashlib.sha256(Path(ENGINE).read_bytes()).hexdigest(),
            'nodes_per_search':NODES,'Threads':1,'Hash_MB':64,'initial_MultiPV':3,'successor_MultiPV':1,
            'hash_cleared_before_each_search':True,'score_perspective':'white',
            'candidate_comparison':'Search the resulting board after each candidate at an identical node limit'}
        for i in ids:
            row=allrows[i];b=chess.Board(row['Starting FEN']);assert b.is_valid()
            def search(position,n):
                key=(position.fen(),n)
                if key not in cache:cache[key]=analyse(engine,position,n)
                return cache[key]
            record={'test_id':i,'starting_fen':b.fen(),'considered':row['Considered Move'],'selected':row['Selected Move'],
                'recorded_rejection_rule':row['Blocked By'],'original':snapshot(b),'engine_initial':search(b,3)}
            for label,column in [('considered','Considered Move'),('selected','Selected Move')]:
                san=row[column]
                try:m=b.parse_san(san)
                except ValueError:
                    record[label+'_evidence']={'input':san,'legal':False,'reason':'No legal SAN move'};continue
                x=b.copy();capture=x.piece_at(m.to_square);canonical=x.san(m);x.push(m)
                record[label+'_evidence']={'input':san,'legal':True,'canonical_san':canonical,'uci':m.uci(),
                    'captured_piece':capture.symbol() if capture else None,'after':snapshot(x),'engine_after_move':search(x,1)}
            sequences=[]
            if row['Considered Move']=='Nxe5':
                sequences += [['Nxe5','Nxe5'],['Nxe5','Qh4'],['Nxe5','Bxd1']]
            if row['Considered Move']=='Ng5':sequences += [['Ng5']]
            if row['Considered Move']=='Bxf7+':sequences += [['Bxf7+','Kxf7','Ng5+']]
            if row['Selected Move']=='Bxa6':sequences += [['Bxa6','bxa6']]
            if i=='031':sequences += [['O-O-D']]
            if i=='039':sequences += [['Nxe5','Nxe5','Qxg4','Nxg4','Bb5+','c6','Nxc6','bxc6','Bxc6+','Ke7','Bxa8','Qxa8','O-O']]
            record['explicit_line_checks']=[line_check(b,line) for line in sequences]
            cases.append(record)
            print(f'Evidence {len(cases)}/20: {i}',flush=True)
    finally:engine.quit()
    data={'schema':'chessgpt-engine-evidence-v2','generated_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
        'engine':metadata,'python_chess':chess.__version__,'platform':platform.platform(),
        'case_count':len(cases),'distinct_fen_count':len({r['starting_fen'] for r in cases}),
        'cached_search_count':len(cache),'cases':cases,'errors':[],
        'interpretation':{'attacks':'Geometric attacks and defenders are not proof of forced capture; use legal moves for legality.',
            'engine':'Finite node-limited Stockfish evidence; centipawns are not proof of material loss.',
            'pv':'One searched line, not a proof all replies are forced. PV material is material in that line only.',
            'line_checks':'Canonical SAN reveals check/checkmate suffix mistakes even when permissive SAN parsing accepts them.'}}
    (ROOT/'evidence/original/engine_evidence.json').write_text(json.dumps(data,indent=2)+'\n')
    print('Evidence complete',flush=True)

if __name__=='__main__':main()
