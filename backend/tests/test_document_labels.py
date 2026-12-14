from uuid import uuid4
from test_documents import account, upload


async def test_private_document_and_chunk_labels_keep_version_and_isolation(client):
    owner = await account(client, 'label_owner')
    other = await account(client, 'label_other')
    doc = (await upload(client, owner, 'although signals concession.')).json()['data']
    detail = (await client.get('/api/v1/documents/'+doc['id'], headers=owner)).json()['data']
    chunk = detail['chunks'][0]['id']
    path = '/api/v1/documents/'+doc['id']+'/labels'
    assert (await client.get(path,headers=other)).status_code == 404
    assert (await client.patch(path,headers=other,json={'tags':['他人的标签']})).status_code == 404
    assert (await client.patch(path,headers=owner,json={'tags':['转折',' 转折 ','让步']})).json()['data'] == {'document':['转折','让步']}
    updated = await client.patch(path,headers=owner,json={'chunk_id':chunk,'tags':['句间逻辑']})
    assert updated.json()['data'] == {'document':['转折','让步'],chunk:['句间逻辑']}
    assert (await client.patch(path,headers=owner,json={'chunk_id':str(uuid4()),'tags':['x']})).status_code == 404
    assert (await client.patch(path,headers=owner,json={'tags':['x'*31]})).status_code == 422
    assert (await client.patch(path,headers=owner,json={'tags':[],'user_id':str(uuid4())})).status_code == 422
    latest = (await client.get('/api/v1/documents/'+doc['id'],headers=owner)).json()['data']
    assert latest['version'] == detail['version']
    assert (await client.patch(path,headers=owner,json={'tags':[]})).json()['data'] == {chunk:['句间逻辑']}
    assert (await client.delete('/api/v1/documents/'+doc['id'],headers=owner)).status_code == 204
    assert (await client.get(path,headers=owner)).status_code == 404
