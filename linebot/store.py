"""Where subscribers live: Firestore in production, a dict in tests.

subscribers/{LINE userId}: varieties (list of series ids), active (bool), created, updated
meta/daily: last_send_date, last_price_date, last_sent, last_skipped
"""
import datetime


class MemoryStore:
    def __init__(self):
        self.subs, self.meta = {}, {}

    def get(self, uid):
        return dict(self.subs[uid]) if uid in self.subs else None

    def follow(self, uid):
        s = self.subs.setdefault(uid, {'varieties': [], 'created': datetime.datetime.now(datetime.timezone.utc)})
        s['active'] = True

    def update(self, uid, **fields):
        s = self.subs.setdefault(uid, {'varieties': [], 'created': datetime.datetime.now(datetime.timezone.utc)})
        s.update(fields)

    def active(self):
        return [(uid, dict(s)) for uid, s in self.subs.items() if s.get('active')]

    def get_meta(self):
        return dict(self.meta)

    def set_meta(self, **fields):
        self.meta.update(fields)


class FirestoreStore:
    def __init__(self, client=None):
        from google.cloud import firestore
        self._fs = firestore
        self.db = client or firestore.Client()
        self.col = self.db.collection('subscribers')
        self.meta_ref = self.db.collection('meta').document('daily')

    def get(self, uid):
        snap = self.col.document(uid).get()
        return snap.to_dict() if snap.exists else None

    def follow(self, uid):
        ref = self.col.document(uid)
        if ref.get().exists:
            ref.set({'active': True, 'updated': self._fs.SERVER_TIMESTAMP}, merge=True)
        else:
            ref.set({'varieties': [], 'active': True, 'created': self._fs.SERVER_TIMESTAMP,
                     'updated': self._fs.SERVER_TIMESTAMP})

    def update(self, uid, **fields):
        ref = self.col.document(uid)
        if not ref.get().exists:
            fields.setdefault('varieties', [])
            fields['created'] = self._fs.SERVER_TIMESTAMP
        fields['updated'] = self._fs.SERVER_TIMESTAMP
        ref.set(fields, merge=True)

    def active(self):
        from google.cloud.firestore_v1.base_query import FieldFilter
        q = self.col.where(filter=FieldFilter('active', '==', True))
        return [(d.id, d.to_dict()) for d in q.stream()]

    def get_meta(self):
        snap = self.meta_ref.get()
        return snap.to_dict() if snap.exists else {}

    def set_meta(self, **fields):
        self.meta_ref.set(fields, merge=True)
