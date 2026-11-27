def score_item(item):
    condition=str(item['condition'] or '').strip().lower()
    if condition in ('excellent','new','like new'): return {'score':95,'label':'VERY GOOD','tip':'This item is in excellent condition and does not need repair.'}
    if condition in ('good','fair'): return {'score':70,'label':'REPAIR & REUSE','tip':'Repair this item if needed, then continue using or pass it on.'}
    if condition in ('poor','damaged','broken'): return {'score':35,'label':'RECYCLE','tip':'Recycle this item or recover usable parts where possible.'}
    return {'score':65,'label':'CHECK CONDITION','tip':'Inspect this item before choosing its next step.'}
def recommendation(item): return score_item(item)['label']
