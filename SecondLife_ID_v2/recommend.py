def score_item(item):
    condition=str(item['condition'] or '').lower(); age=int(item['age'] or 0)
    if condition in ('excellent','new','like new') and age<=3: return {'score':95,'label':'READY TO REUSE','tip':'Keep using it or pass it on while it is in good shape.'}
    if condition in ('good','fair') or condition in ('excellent','new','like new') : return {'score':80,'label':'REPAIR & REUSE','tip':'Consider a small repair and continue using the item.'}
    if condition in ('poor','damaged','broken'): return {'score':35,'label':'RECYCLE','tip':'Check whether repair or parts recovery is practical.'}
    return {'score':65,'label':'CHECK CONDITION','tip':'Inspect this item before choosing its next step.'}
def recommendation(item): return score_item(item)['label']
