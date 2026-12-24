"""
Business name abbreviation mappings for normalization
"""
ABBREVIATION_MAP = {
        # Private/Public
        'pvt': 'private',
        'pvt.': 'private',
        'priv': 'private',
        'priv.': 'private',
        'pub': 'public',
        'pub.': 'public',
        
        # Limited
        'ltd': 'limited',
        'ltd.': 'limited',
        'lmtd': 'limited',
        'limtd': 'limited',
        
        # Limited Liability Partnership
        'llp': 'limited liability partnership',
        'l.l.p': 'limited liability partnership',
        'l.l.p.': 'limited liability partnership',
        
        # Corporation
        'corp': 'corporation',
        'corp.': 'corporation',
        'corpn': 'corporation',
        'corpn.': 'corporation',
        
        # Company
        'co': 'company',
        'co.': 'company',
        'coy': 'company',
        'coy.': 'company',
        
        # Incorporated
        'inc': 'incorporated',
        'inc.': 'incorporated',
        'incorp': 'incorporated',
        'incorp.': 'incorporated',
        
        # Association
        'assn': 'association',
        'assn.': 'association',
        'asso': 'association',
        'asso.': 'association',
        'assoc': 'association',
        'assoc.': 'association',
        
        # Enterprise/Enterprises
        'ent': 'enterprise',
        'ent.': 'enterprise',
        'enterp': 'enterprise',
        'enterp.': 'enterprise',
        'ents': 'enterprises',
        'ents.': 'enterprises',
        
        # Industries
        'ind': 'industries',
        'ind.': 'industries',
        'inds': 'industries',
        'inds.': 'industries',
        'indus': 'industries',
        'indus.': 'industries',
        
        # Manufacturing
        'mfg': 'manufacturing',
        'mfg.': 'manufacturing',
        'manuf': 'manufacturing',
        'manuf.': 'manufacturing',
        
        # International
        'intl': 'international',
        'intl.': 'international',
        'int': 'international',
        'int.': 'international',
        
        # Brothers
        'bros': 'brothers',
        'bros.': 'brothers',
        'bro': 'brothers',
        'bro.': 'brothers',
        
        # And
        '&': 'and',
        'n': 'and',  # as in "m n associates"
        
        # Technology/Technologies
        'tech': 'technologies',
        'tech.': 'technologies',
        'techs': 'technologies',
        'techs.': 'technologies',
        'technol': 'technologies',
        'technol.': 'technologies',
        
        # Services
        'svc': 'services',
        'svc.': 'services',
        'svcs': 'services',
        'svcs.': 'services',
        'serv': 'services',
        'serv.': 'services',
        
        # Solutions
        'soln': 'solutions',
        'soln.': 'solutions',
        'solns': 'solutions',
        'solns.': 'solutions',
        
        # Systems
        'sys': 'systems',
        'sys.': 'systems',
        'syst': 'systems',
        'syst.': 'systems',
        
        # Group
        'grp': 'group',
        'grp.': 'group',
        
        # Laboratory/Laboratories
        'lab': 'laboratory',
        'lab.': 'laboratory',
        'labs': 'laboratories',
        'labs.': 'laboratories',
        
        # Products
        'prod': 'products',
        'prod.': 'products',
        'prods': 'products',
        'prods.': 'products',
        
        # General
        'gen': 'general',
        'gen.': 'general',
        'genl': 'general',
        'genl.': 'general',
        
        # Management
        'mgmt': 'management',
        'mgmt.': 'management',
        'mgt': 'management',
        'mgt.': 'management',
        
        # Development
        'dev': 'development',
        'dev.': 'development',
        'devt': 'development',
        'devt.': 'development',
        'devel': 'development',
        'devel.': 'development',
        
        # Proprietor/Proprietorship
        'prop': 'proprietor',
        'prop.': 'proprietor',
        
        # Partnership
        'pship': 'partnership',
        'p.ship': 'partnership',
        
        # Department
        'dept': 'department',
        'dept.': 'department',
        'deptt': 'department',
        'deptt.': 'department',
        
        # Government
        'govt': 'government',
        'govt.': 'government',
        'gov': 'government',
        'gov.': 'government',

# ================== Indian legal entity types ==================
        'plc': 'public limited company',
        'plc.': 'public limited company',

        'opc': 'one person company',
        'opc.': 'one person company',

        'ul': 'unlimited',
        'ul.': 'unlimited',

        'trust': 'trust',
        'soc': 'society',
        'soc.': 'society',

        'ngo': 'non government organization',

        'co-op': 'cooperative',
        'coop': 'cooperative',

# ================== Trading / business activity ==================
        'trd': 'trading',
        'trd.': 'trading',
        'trdg': 'trading',
        'trdg.': 'trading',
        'trade': 'trading',

        'const': 'construction',
        'const.': 'construction',
        'constr': 'construction',
        'constr.': 'construction',

        'infra': 'infrastructure',
        'infra.': 'infrastructure',

        'logi': 'logistics',
        'logi.': 'logistics',

        'trans': 'transport',
        'trans.': 'transport',
        'transportation': 'transport',

        'supp': 'suppliers',
        'suppl': 'suppliers',

        'dist': 'distributors',
        'dist.': 'distributors',
        'distrib': 'distributors',

        'whse': 'warehouse',
        'whse.': 'warehouse',

        'consult': 'consultancy',
        'consult.': 'consultancy',

# ================== Professional services ==================
        'ca': 'chartered accountants',
        'cs': 'company secretaries',
        'adv': 'advocates',
        'adv.': 'advocates',

        'fin': 'finance',
        'fin.': 'finance',

        'consults': 'consultancy',
    }