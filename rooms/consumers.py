"""The room's live connection. Every open page of a room (host and joiners) holds one socket.

The socket only carries "something changed" events; pages refetch the HTML they need.
A joiner's open sockets are counted on Member.connections, which is what "in the room" means.
"""
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.db.models import F

from .models import SERVER_BOOT, Member, Room
from .services import group_name

NOT_ALLOWED = 4403  # the page should send the person back to the join screen


def member_key(room_id):
    """Session key holding this browser's Member id for a room."""
    return f"member_{room_id}"


class RoomConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.room = self.member_id = None
        code = self.scope["url_route"]["kwargs"]["code"].upper()
        self.room, self.member_id, is_host = await self.identify(code)
        if self.room is None or not (is_host or self.member_id):
            await self.accept()  # accept-then-close so the page can read the close code
            await self.close(code=NOT_ALLOWED)
            return
        self.group = group_name(self.room.id)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        if self.member_id:
            await self.count_connection(+1)
            await self.channel_layer.group_send(self.group, {"type": "room.event", "event": "people"})

    async def disconnect(self, code):
        if self.room is None or not hasattr(self, "group"):
            return
        await self.channel_layer.group_discard(self.group, self.channel_name)
        if self.member_id:
            await self.count_connection(-1)
            await self.channel_layer.group_send(self.group, {"type": "room.event", "event": "people"})

    async def room_event(self, message):
        await self.send_json({"event": message["event"]})
        if message["event"] == "people" and self.member_id and not await self.still_member():
            await self.close(code=NOT_ALLOWED)  # removed from the room

    @database_sync_to_async
    def identify(self, code):
        room = Room.objects.filter(code=code, closed_at__isnull=True).first()
        if room is None:
            return None, None, False
        user = self.scope.get("user")
        is_host = bool(user and user.is_authenticated and user.pk == room.host_id)
        member_id = self.scope["session"].get(member_key(room.id))
        if member_id and not Member.objects.filter(pk=member_id, room=room).exists():
            member_id = None
        return room, member_id, is_host

    @database_sync_to_async
    def count_connection(self, delta):
        members = Member.objects.filter(pk=self.member_id)
        if delta > 0:
            # A count from before a restart is stale: start again from this connection.
            members.exclude(server_boot=SERVER_BOOT).update(server_boot=SERVER_BOOT, connections=0)
        else:
            members = members.filter(connections__gt=0)
        members.filter(server_boot=SERVER_BOOT).update(connections=F("connections") + delta)

    @database_sync_to_async
    def still_member(self):
        """Still in the room, and the room still open (the host may have closed it)."""
        return Member.objects.filter(pk=self.member_id, room__closed_at__isnull=True).exists()
