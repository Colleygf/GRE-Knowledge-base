"""Interactive first administrator bootstrap; never changes an existing account."""
import asyncio
import getpass
import re
from sqlalchemy import select,func
from app.db.session import SessionLocal
from app.models.user import UserProfile
from app.core.security import hash_password
from app.services.audit_service import record_audit
from app.services.runtime_policy_service import management_lock
async def bootstrap(username,display_name,password):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{3,64}',username) or not 1<=len(display_name)<=20 or len(password)<12:raise ValueError('用户名3至64字符，显示名1至20字符，密码至少12字符')
    async with SessionLocal() as db:
        await management_lock(db)
        if await db.scalar(select(func.count()).select_from(UserProfile).where(UserProfile.role=='admin',UserProfile.status=='active')):raise ValueError('已有管理员，请使用现有管理员的角色管理流程')
        if await db.scalar(select(UserProfile.id).where(UserProfile.username==username)):raise ValueError('用户名已存在，不会提升现有账户')
        row=UserProfile(username=username,display_name=display_name,password_hash=hash_password(password),role='admin',status='active')
        db.add(row);await db.flush()
        record_audit(db,row.id,'admin.bootstrap',{'kind':'user','id':str(row.id)},{'role':'admin'},'bootstrap-admin')
        await db.commit()
    return row.id

def main():
    username=input('新管理员用户名: ').strip();display_name=input('显示名称: ').strip()
    password=getpass.getpass('新密码（至少12字符）: ');repeated=getpass.getpass('再次输入密码: ')
    if password!=repeated:raise SystemExit('密码不一致，未创建账户')
    try:asyncio.run(bootstrap(username,display_name,password))
    except ValueError as exc:raise SystemExit(str(exc)) from None
    print('管理员已创建，请通过登录页登录。')
if __name__=='__main__':main()
