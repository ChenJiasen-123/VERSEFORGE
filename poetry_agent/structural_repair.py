"""Narrow, logged repair proposals for an extra duplicated terminal character."""
import copy
import re


def duplicated_terminal_proposal(poem,expected_lengths):
    """Return a proposal, not approval; the entire result needs fresh review."""
    if len(poem['lines'])!=len(expected_lengths):return None
    proposed=copy.deepcopy(poem);edits=[]
    for i,(line,length) in enumerate(zip(poem['lines'],expected_lengths)):
        positions=[m.start() for m in re.finditer(r'[\u4e00-\u9fff]',line)]
        if len(positions)==length:continue
        if len(positions)!=length+1 or len(positions)<2:return None
        a,b=positions[-2:]
        if b!=a+1 or line[a]!=line[b]:return None
        if any('\u4e00'<=c<='\u9fff' for c in line[b+1:]):return None
        proposed['lines'][i]=line[:b]+line[b+1:]
        edits.append({'line':i+1,'removed_character':line[b],'offset':b,'reason':'one_extra_terminal_duplicate'})
    return {'poem':proposed,'edits':edits,'requires_fresh_review':True} if edits else None
