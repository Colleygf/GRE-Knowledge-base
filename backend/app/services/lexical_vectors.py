"""Deterministic lexical feature vectors; this is not semantic model embedding."""
import hashlib,math,re,unicodedata
from collections import Counter
VERSION='hash-ngram-v1-1024'
DIMENSIONS=1024
STOP={'a','an','the','is','are','was','were','be','and','or','to','of','in','on','for','with','as','it','this','that'}
def vectorize(text):
    text=unicodedata.normalize('NFKC',text).casefold()
    features=Counter()
    for token in re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+',text):
        if token in STOP:continue
        if re.fullmatch(r'[a-z0-9]+',token):
            features['word:'+token]+=2
            padded='^'+token+'$'
            for n in range(len(padded)-2):features['tri:'+padded[n:n+3]]+=1
        else:
            for char in token:features['char:'+char]+=1
            for n in range(len(token)-1):features['bi:'+token[n:n+2]]+=2
    hashed=Counter()
    for feature,count in features.items():
        index=int.from_bytes(hashlib.sha256(feature.encode()).digest()[:4],'big')%DIMENSIONS
        hashed[index]+=count
    norm=math.sqrt(sum(v*v for v in hashed.values()))
    return {str(i):round(v/norm,9) for i,v in sorted(hashed.items())} if norm else {}
def cosine(left,right):return sum(weight*right.get(index,0) for index,weight in left.items())
