def _number(value, default=0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get_repair_count(item):
    return int(item.get('repair_count', 0) if hasattr(item, 'get') else item['repair_count'])


def score_item(item):
    """Return a deterministic, estimated sustainability score out of 100."""
    condition = str(item['condition'] if hasattr(item, '__getitem__') and item['condition'] else '').strip().lower()
    condition_points = {
        'excellent': 50,
        'new': 50,
        'good': 42,
        'average': 32,
        'fair': 32,
        'poor': 18,
        'broken': 10,
    }.get(condition, 28)

    repair_count = 0
    try:
        repair_count = int(item['repair_count'])
    except (KeyError, TypeError, ValueError):
        pass
    repair_points = min(15, repair_count * 5)

    selling_price = _number(item['price'])
    original_price = _number(item['original_price']) if 'original_price' in item.keys() else selling_price
    if original_price <= 0:
        original_price = selling_price
    savings = max(0, original_price - selling_price)
    savings_ratio = (savings / original_price) if original_price > 0 else 0
    savings_points = min(35, round(savings_ratio * 35, 2))

    score = max(0, min(100, round(condition_points + repair_points + savings_points)))
    if score >= 80:
        label, tip = 'EXCELLENT SECOND LIFE', 'Strong reuse potential and meaningful estimated savings.'
    elif score >= 60:
        label, tip = 'VERY GOOD', 'A practical reuse choice with good reuse potential.'
    elif score >= 40:
        label, tip = 'REPAIR & REUSE', 'Continue only after checking the item and needed repairs.'
    else:
        label, tip = 'RECYCLE', 'Parts recovery or responsible recycling may be the best next step.'

    return {
        'score': int(score),
        'label': label,
        'tip': tip,
        'repair_count': repair_count,
        'estimated_savings': round(savings, 2),
    }


def recommendation(item):
    return score_item(item)['label']


def smart_reuse_match(items, category='', budget=None, condition=''):
    """Filter and rank available products using explicit preference scores."""
    category = str(category or '').strip().lower()
    condition = str(condition or '').strip().lower()
    try:
        budget = float(budget) if budget not in (None, '') else None
    except (TypeError, ValueError):
        budget = None

    matches = []
    for item in items:
        if str(item['status']).lower() == 'sold':
            continue
        price = _number(item['price'])
        item_category = str(item['category'] or '').strip().lower()
        item_condition = str(item['condition'] or '').strip().lower()

        if category and item_category != category:
            continue
        if budget is not None and price > budget:
            continue
        if condition and condition != 'any' and item_condition != condition:
            continue

        rank = 0
        reasons = []
        if category and item_category == category:
            rank += 100
            reasons.append('matches your category')
        if condition and condition != 'any' and item_condition == condition:
            rank += 60
            reasons.append('matches your preferred condition')
        if budget is not None:
            budget_space = max(0, budget - price)
            rank += min(40, int((budget_space / budget) * 40)) if budget > 0 else 0
            reasons.append('is within your budget')

        score = score_item(item)['score']
        rank += score
        if not reasons:
            reasons.append('is currently available')

        enriched = dict(item)
        enriched['match_rank'] = rank
        enriched['match_reason'] = 'Recommended because it ' + ' and '.join(reasons) + '.'
        enriched['secondlife'] = score_item(item)
        matches.append(enriched)

    matches.sort(key=lambda x: (x['match_rank'], x['secondlife']['score'], -_number(x['price'])), reverse=True)
    return matches
