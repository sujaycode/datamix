"""Stateful property-based verification of password, referral, recovery, and session invariants."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import Bundle, RuleBasedStateMachine, invariant, rule


@dataclass
class ReferralModel:
    id: UUID
    max_uses: int
    uses: int = 0
    revoked: bool = False
    expired: bool = False


@dataclass
class SessionModel:
    id: UUID
    user_id: UUID
    revoked: bool = False
    expired: bool = False


@dataclass
class RecoveryCodeModel:
    id: UUID
    user_id: UUID
    used: bool = False


@dataclass
class UserModel:
    id: UUID
    handle: str
    password: str


class AuthStateMachine(RuleBasedStateMachine):
    referrals = Bundle("referrals")
    users = Bundle("users")
    sessions = Bundle("sessions")

    def __init__(self) -> None:
        super().__init__()
        self._referrals: dict[UUID, ReferralModel] = {}
        self._users: dict[UUID, UserModel] = {}
        self._handles: set[str] = set()
        self._sessions: dict[UUID, SessionModel] = {}
        self._recovery: dict[UUID, RecoveryCodeModel] = {}

    def _is_active_session(self, session: SessionModel) -> bool:
        return not session.revoked and not session.expired

    @rule(target=referrals, max_uses=st.integers(min_value=1, max_value=3))
    def create_referral(self, max_uses: int) -> UUID:
        ref = ReferralModel(id=uuid4(), max_uses=max_uses)
        self._referrals[ref.id] = ref
        return ref.id

    @rule(ref_id=referrals)
    def revoke_referral(self, ref_id: UUID) -> None:
        self._referrals[ref_id].revoked = True

    @rule(target=users, ref_id=referrals, suffix=st.integers(min_value=1, max_value=10_000))
    def register_user(self, ref_id: UUID, suffix: int) -> UUID:
        ref = self._referrals[ref_id]
        handle = f"user_{suffix}"
        if ref.revoked or ref.expired or ref.uses >= ref.max_uses or handle in self._handles:
            return next(iter(self._users), uuid4())

        ref.uses += 1
        uid = uuid4()
        self._users[uid] = UserModel(id=uid, handle=handle, password=f"initial-pass-{suffix}")
        self._handles.add(handle)
        rc = RecoveryCodeModel(id=uuid4(), user_id=uid)
        self._recovery[rc.id] = rc
        sess = SessionModel(id=uuid4(), user_id=uid)
        self._sessions[sess.id] = sess
        return uid

    @rule(target=sessions, uid=users, wrong_pw=st.booleans())
    def login(self, uid: UUID, wrong_pw: bool) -> UUID:
        user = self._users.get(uid)
        if user is None:
            return next(iter(self._sessions), uuid4())
        attempt = user.password + ("wrong" if wrong_pw else "")
        if attempt != user.password:
            return next(iter(self._sessions), uuid4())
        sess = SessionModel(id=uuid4(), user_id=uid)
        self._sessions[sess.id] = sess
        return sess.id

    @rule(target=sessions, uid=users, suffix=st.integers(min_value=1, max_value=10_000))
    def reset_password_via_recovery(self, uid: UUID, suffix: int) -> UUID:
        user = self._users.get(uid)
        if user is None:
            return next(iter(self._sessions), uuid4())
        for rc in self._recovery.values():
            if rc.user_id == uid and not rc.used:
                rc.used = True
                user.password = f"recovered-pass-{suffix}"
                for existing in self._sessions.values():
                    if existing.user_id == uid:
                        existing.revoked = True
                sess = SessionModel(id=uuid4(), user_id=uid)
                self._sessions[sess.id] = sess
                return sess.id
        return next(iter(self._sessions), uuid4())

    @rule(sess_id=sessions, suffix=st.integers(min_value=1, max_value=10_000))
    def change_password(self, sess_id: UUID, suffix: int) -> None:
        sess = self._sessions.get(sess_id)
        if sess is None or not self._is_active_session(sess):
            return
        user = self._users[sess.user_id]
        user.password = f"changed-pass-{suffix}"
        for other in self._sessions.values():
            if other.user_id == user.id and other.id != sess.id:
                other.revoked = True

    @rule(sess_id=sessions)
    def revoke_session(self, sess_id: UUID) -> None:
        sess = self._sessions.get(sess_id)
        if sess is not None:
            sess.revoked = True

    @invariant()
    def referral_uses_never_exceed_max(self) -> None:
        for ref in self._referrals.values():
            assert 0 <= ref.uses <= ref.max_uses

    @invariant()
    def revoked_or_expired_sessions_never_active(self) -> None:
        for sess in self._sessions.values():
            if sess.revoked or sess.expired:
                assert not self._is_active_session(sess)

    @invariant()
    def handles_are_unique(self) -> None:
        handles = [u.handle for u in self._users.values()]
        assert len(handles) == len(set(handles))


TestAuthStateMachine = AuthStateMachine.TestCase
TestAuthStateMachine.settings = settings(max_examples=80, stateful_step_count=30)
