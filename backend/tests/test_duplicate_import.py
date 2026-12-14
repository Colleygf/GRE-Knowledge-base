from test_documents import account, upload


async def test_duplicate_confirmation_is_owner_scoped_and_does_not_replace_history(client):
    owner = await account(client, 'duplicate_owner')
    other = await account(client, 'duplicate_other')
    first = await upload(client, owner, 'Duplicate original content.')
    assert first.status_code == 201
    repeated = await upload(client, owner, 'Duplicate original content.')
    assert repeated.status_code == 409 and repeated.json()['code'] == 'DUPLICATE_DOCUMENT'
    assert (await upload(client, other, 'Duplicate original content.')).status_code == 201
    confirmed = await client.post('/api/v1/documents', headers=owner,
        data={'title':'单独副本', 'source_ref':'原创测试', 'confirm_duplicate':'true'},
        files={'file':('copy.txt', b'Duplicate original content.', 'text/plain')})
    assert confirmed.status_code == 201 and confirmed.json()['data']['id'] != first.json()['data']['id']
    docs = (await client.get('/api/v1/documents',headers=owner)).json()['data']
    assert len(docs) == 2
