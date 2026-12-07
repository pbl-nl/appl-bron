"""Host-only BRON administration. Uses the same validation and audit as the UI."""
import argparse
import asyncio
import getpass
import json
from dotenv import load_dotenv
from fastapi import HTTPException
from backend.config import ROOT,Settings
from backend.store import Store
from backend.administration import Administration,AccountChange,GroupChange,CollectionChange,Grant


def parser():
    root = argparse.ArgumentParser(description='BRON: gebruikers, groepen en collectierechten beheren op de server.')
    commands = root.add_subparsers(dest='command',required=True)
    commands.add_parser('list',help='Toon gebruikers, groepen, organisatiecollecties en het wijzigingslogboek als JSON.')
    users = commands.add_parser('user-set',help='Gebruiker vooraf toevoegen, rechten wijzigen of toegang herstellen.')
    users.add_argument('email')
    users.add_argument('--role',choices=['member','curator','admin'],required=True)
    users.add_argument('--inactive',action='store_true',help='Blokkeer toegang; laat dit weg om toegang te activeren.')
    users.add_argument('--revision',type=int,help='Optionele verwachte versie; standaard wordt de huidige versie gebruikt.')
    groups = commands.add_parser('group-set',help='Maak of wijzig een groep; --member vervangt de ledenlijst.')
    groups.add_argument('name')
    groups.add_argument('--id',help='ID van een bestaande groep; zonder ID wordt een nieuwe groep gemaakt.')
    groups.add_argument('--member',action='append',default=[],help='E-mailadres, herhaalbaar; zonder leden wordt de groep leeg.')
    groups.add_argument('--inactive',action='store_true')
    groups.add_argument('--revision',type=int)
    collections = commands.add_parser('collection-set',help='Wijzig publiek en groepsrechten van een organisatiecollectie.')
    collections.add_argument('id')
    collections.add_argument('--audience',choices=['organisation','groups'],required=True)
    collections.add_argument('--grant',action='append',default=[],help='GROUP_UUID:read of GROUP_UUID:edit; vervangt de rechtenlijst.')
    collections.add_argument('--name')
    collections.add_argument('--description')
    collections.add_argument('--revision',type=int)
    return root


async def execute(args):
    load_dotenv(ROOT/'.env.local');load_dotenv(ROOT/'.env')
    store = await Store(Settings()).open()
    try:
        admin = Administration.for_cli(store,getpass.getuser())
        state = await admin.state()
        if args.command == 'list':
            return state
        if args.command == 'user-set':
            existing = next((u for u in state['accounts'] if u['email']==args.email.strip().lower()),None)
            revision = args.revision if args.revision is not None else existing['revision'] if existing else 0
            return await admin.account(AccountChange(email=args.email,role=args.role,active=not args.inactive,revision=revision))
        if args.command == 'group-set':
            existing = next((g for g in state['groups'] if g['id']==args.id),None)
            revision = args.revision if args.revision is not None else existing['revision'] if existing else 0
            return await admin.group(GroupChange(name=args.name,emails=args.member,active=not args.inactive,revision=revision),args.id)
        existing = next((c for c in state['collections'] if c['id']==args.id),None)
        if not existing:
            raise HTTPException(404,'Organisatiecollectie niet gevonden.')
        grants = []
        for value in args.grant:
            if ':' not in value:
                raise ValueError('Gebruik --grant GROUP_UUID:read of GROUP_UUID:edit.')
            group,permission = value.rsplit(':',1)
            grants.append(Grant(group_id=group,permission=permission))
        return await admin.collection(args.id,CollectionChange(
            name=args.name if args.name is not None else existing['name'],
            description=args.description if args.description is not None else existing['description'],
            visibility=args.audience,grants=grants,
            revision=args.revision if args.revision is not None else existing['revision']))
    finally:
        await store.close()


if __name__=='__main__':
    cli = parser()
    args = cli.parse_args()
    try:
        print(json.dumps(asyncio.run(execute(args)),ensure_ascii=False,indent=2))
    except (HTTPException,ValueError) as error:
        cli.exit(2,str(getattr(error,'detail',error))+'\n')
