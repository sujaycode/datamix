"""Stateful property-based verification of the auth, referral, passkey, and recovery model."""

from dataclasses import dataclass, field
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
class PasskeyModel:
    id: UUID
    user_id: UUID
    sign_count: int = 0


@dataclass
class ChallengeModel:
    id: UUID
    purpose: str
    user_id: UUID | None
    referral_id: UUID | None = None
    consumed: bool = False
    expired: bool = False


@dataclass
class SessionModel:
    id: UUID
    user_id: UUID
    scope: str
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
    passkeys: list[PasskeyModel] = field(default_factory=list)


class AuthStateMachine(RuleBasedStateMachine):
    referrals = Bundle("referrals")
    users = Bundle("users")
    sessions = Bundle("sessions")
    challenges = Bundle("challenges")
    recovery_codes = Bundle("recovery_codes")

    def __init__(self) -> None:
        super().__init__()
        self._referrals: dict[UUID, ReferralModel] = {}
        self._users: dict[UUID, UserModel] = {}
        self._handles: set[str] = set()
        self._sessions: dict[UUID, SessionModel] = {}
        self._challenges: dict[UUID, ChallengeModel] = {}
        self._recovery: dict[UUID, RecoveryCodeModel] = {}

    def _can_access_full(self, session: SessionModel) -> bool:
        return not session.revoked and not session.expired and session.scope == "full"

    @rule(target=referrals, max_uses=st.integers(min_value=1, max_value=3))
    def create_referral(self, max_uses: int) -> UUID:
        ref = ReferralModel(id=uuid4(), max_uses=max_uses)
        self._referrals[ref.id] = ref
        return ref.id

    @rule(ref_id=referrals)
    def revoke_referral(self, ref_id: UUID) -> None:
        self._referrals[ref_id].revoked = True

    @rule(target=challenges, ref_id=referrals)
    def issue_register_challenge(self, ref_id: UUID) -> UUID:
        ch = ChallengeModel(id=uuid4(), purpose="register", user_id=None, referral_id=ref_id)
        self._challenges[ch.id] = ch
        return ch.id

    @rule(ch_id=challenges)
    def expire_challenge(self, ch_id: UUID) -> None:
        self._challenges[ch_id].expired = True

    @rule(target=users, ch_id=challenges, suffix=st.integers(min_value=1, max_value=10_000))
    def complete_registration(self, ch_id: UUID, suffix: int) -> UUID:
        ch = self._challenges[ch_id]
        handle = f"user_{suffix}"
        if ch.purpose != "register" or ch.consumed or ch.expired:
            return next(iter(self._users), uuid4())
        ch.consumed = True

        assert ch.referral_id is not None
        ref = self._referrals[ch.referral_id]
        if ref.revoked or ref.expired or ref.uses >= ref.max_uses or handle in self._handles:
            return next(iter(self._users), uuid4())

        ref.uses += 1
        uid = uuid4()
        pk = PasskeyModel(id=uuid4(), user_id=uid, sign_count=1)
        self._users[uid] = UserModel(id=uid, handle=handle, passkeys=[pk])
        self._handles.add(handle)
        code = RecoveryCodeModel(id=uuid4(), user_id=uid)
        self._recovery[code.id] = code
        sess = SessionModel(id=uuid4(), user_id=uid, scope="full")
        self._sessions[sess.id] = sess
        return uid

    @rule(target=sessions, uid=users, next_count=st.integers(min_value=0, max_value=20))
    def login_with_passkey(self, uid: UUID, next_count: int) -> UUID:
        user = self._users.get(uid)
        if user is None or not user.passkeys:
            return next(iter(self._sessions), uuid4())
        pk = user.passkeys[0]
        # W3C monotonicity rule: non-zero counter must strictly increase.
        if (pk.sign_count > 0 or next_count > 0) and next_count <= pk.sign_count:
            return next(iter(self._sessions), uuid4())
        pk.sign_count = next_count
        sess = SessionModel(id=uuid4(), user_id=uid, scope="full")
        self._sessions[sess.id] = sess
        return sess.id

    @rule(target=sessions, uid=users)
    def redeem_recovery(self, uid: UUID) -> UUID:
        for rc in self._recovery.values():
            if rc.user_id == uid and not rc.used:
                rc.used = True
                sess = SessionModel(id=uuid4(), user_id=uid, scope="recovery_rebind")
                self._sessions[sess.id] = sess
                return sess.id
        return next(iter(self._sessions), uuid4())

    @rule(sess_id=sessions)
    def enroll_passkey_and_upgrade(self, sess_id: UUID) -> None:
        sess = self._sessions.get(sess_id)
        if sess is None or sess.revoked or sess.expired:
            return
        user = self._users[sess.user_id]
        user.passkeys.append(PasskeyModel(id=uuid4(), user_id=user.id, sign_count=0))
        if sess.scope == "recovery_rebind":
            sess.revoked = True
            upgraded = SessionModel(id=uuid4(), user_id=user.id, scope="full")
            self._sessions[upgraded.id] = upgraded

    @rule(uid=users)
    def attempt_delete_passkey(self, uid: UUID) -> None:
        user = self._users.get(uid)
        if user is None or len(user.passkeys) <= 1:
            return
        user.passkeys.pop()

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
    def every_user_keeps_at_least_one_passkey(self) -> None:
        for user in self._users.values():
            assert len(user.passkeys) >= 1

    @invariant()
    def recovery_sessions_never_have_full_access(self) -> None:
        for sess in self._sessions.values():
            if sess.scope == "recovery_rebind":
                assert not self._can_access_full(sess)
            if sess.revoked or sess.expired:
                assert not self._can_access_full(sess)


TestAuthStateMachine = AuthStateMachine.TestCase
TestAuthStateMachine.settings = settings(max_examples=80, stateful_step_count=30)
