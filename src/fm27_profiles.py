"""Bounded extra player inputs, independently checked against native recordings."""
import struct

# ID, minimum, maximum. No user-supplied addresses or arbitrary memory writes.
FIELDS={
 'height_cm':(0,140,220),'age':(1,14,60),
 'professionalism':(2,1,20),'loyalty':(3,1,20),'sportsmanship':(4,1,20),
 'temperament':(5,1,20),'pressure':(6,1,20),'ambition':(7,1,20),'adaptability':(8,1,20),
 'traits_low':(9,0,0xffffffff),'traits_high':(10,0,0xffffffff),
 'current_ability':(11,0,200),'home_reputation':(12,0,10000),'current_reputation':(13,0,10000),'world_reputation':(14,0,10000),
 'condition':(15,0,10000),'sharpness':(16,0,10000),'sharpness_secondary':(17,0,10000),
 'fatigue_raw':(18,0,65535),'weight_kg':(19,40,140),
 'team_cohesion':(20,0,100),'club_cohesion':(21,0,100),'morale':(22,1,20),
}
def normalize(data):
 if not isinstance(data,dict)or set(data)-set(FIELDS):raise ValueError('未知球员扩展输入')
 result={}
 for key,value in data.items():
  _,lo,hi=FIELDS[key]
  if type(value)is not int or not lo<=value<=hi:raise ValueError('球员扩展输入范围无效: '+key)
  result[key]=value
 return result

def sample_values(match, prefix, attributes):
 """A sample player's own profile, which the engine uses for any field a scenario leaves out.

 `match` is the match sample. `prefix` and `attributes` are the player's in the editor
 snapshot. Reputation, ability and traits follow the attributes in the match sample.
 """
 start=match.find(attributes)
 if start<0 or match.find(attributes,start+1)>=0:raise ValueError('比赛样本缺少球员资料')
 home,current,world,ability=struct.unpack_from('<4H',match,start+81)
 low,high=struct.unpack_from('<2I',match,start+231)
 result={'height_cm':round(struct.unpack_from('<f',prefix,108)[0]*100),'weight_kg':prefix[112],'age':prefix[121],
         'home_reputation':home,'current_reputation':current,'world_reputation':world,
         'current_ability':ability,'traits_low':low,'traits_high':high}
 for key in ('professionalism','loyalty','sportsmanship','temperament','pressure','ambition','adaptability'):
  result[key]=prefix[112+FIELDS[key][0]]
 return normalize(result)

SAMPLES={} # sample_values of every sample player, by native_id
def move(player, native_id):
 """The player in the place of sample player `native_id`, with all of their own profile.

 A field left out would take the value of the sample player whose place it is.
 """
 profile=dict(player.get('native_profile',{}))
 if player['native_id']!=native_id:
  for key,value in SAMPLES[player['native_id']].items():profile.setdefault(key,value)
 return {**player,'native_id':native_id,'native_profile':profile}

# Controlled initial state, applied to both complete rosters before preparation.
CONTROLLED_START={"condition":10000,"sharpness":10000,"sharpness_secondary":10000,"fatigue_raw":0,"team_cohesion":80,"club_cohesion":100,"morale":20}
