from datetime import datetime
import re
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StrictBool,
    TypeAdapter,
    ValidationError,
    model_validator,
)


Role = Literal["user", "authorized_responder", "administrator"]
ContactChannel = Literal["EMAIL", "SMS", "WHATSAPP"]
_EMAIL_ADAPTER = TypeAdapter(EmailStr)


def validate_contact_destination(channel: ContactChannel, destination: str) -> str:
    value = destination.strip()
    if channel == "EMAIL":
        try:
            return str(_EMAIL_ADAPTER.validate_python(value))
        except ValidationError as exc:
            raise ValueError("Provide a valid email address for this contact.") from exc
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", value):
        raise ValueError("Provide a valid international phone number starting with +.")
    return value


def validate_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    if not any(character.isupper() for character in password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not any(character.islower() for character in password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not any(character.isdigit() for character in password):
        raise ValueError("Password must contain at least one digit.")
    return password


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)

    @model_validator(mode="after")
    def password_is_strong(self):
        validate_password(self.password)
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)

    @model_validator(mode="after")
    def password_is_strong(self):
        validate_password(self.new_password)
        return self


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, min_length=2, max_length=120)


class ResponderCreateRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)

    @model_validator(mode="after")
    def password_is_strong(self):
        validate_password(self.password)
        return self


class ResponderStatusRequest(BaseModel):
    is_active: bool


class RoleChangeRequest(BaseModel):
    role: Role


class SosActivationRequest(BaseModel):
    description: str | None = Field(default=None, max_length=2000)
    share_location: bool = False
    include_location_in_notifications: bool = False
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def location_requires_explicit_consent(self):
        has_coordinates = self.latitude is not None or self.longitude is not None
        if has_coordinates and not self.share_location:
            raise ValueError("Coordinates require explicit location-sharing consent.")
        if self.share_location and (self.latitude is None or self.longitude is None):
            raise ValueError("Both coordinates are required when sharing location.")
        if self.include_location_in_notifications and not self.share_location:
            raise ValueError("Location must be shared with the incident before it can be included in simulated notifications.")
        return self


class CancelIncidentRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class IncidentEventResponse(BaseModel):
    event_type: str
    detail: str | None
    created_at: datetime


class NotificationResponse(BaseModel):
    status: str
    channel: str
    created_at: datetime


class ContactCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=2, max_length=120)
    relationship_label: str | None = Field(default=None, max_length=80)
    channel: ContactChannel
    contact_reference: str = Field(min_length=3, max_length=320)

    @model_validator(mode="after")
    def validate_destination(self):
        self.display_name = self.display_name.strip()
        if len(self.display_name) < 2:
            raise ValueError("Contact name must contain at least two characters.")
        if self.relationship_label is not None:
            self.relationship_label = self.relationship_label.strip() or None
        self.contact_reference = validate_contact_destination(
            self.channel, self.contact_reference
        )
        return self


class ContactUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    relationship_label: str | None = Field(default=None, max_length=80)
    channel: ContactChannel | None = None
    contact_reference: str | None = Field(default=None, min_length=3, max_length=320)

    @model_validator(mode="after")
    def require_an_update(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one contact field to update.")
        for field in ("display_name", "channel", "contact_reference"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be cleared.")
        if self.display_name is not None:
            self.display_name = self.display_name.strip()
            if len(self.display_name) < 2:
                raise ValueError("Contact name must contain at least two characters.")
        if self.relationship_label is not None:
            self.relationship_label = self.relationship_label.strip() or None
        if self.channel is not None and self.contact_reference is not None:
            self.contact_reference = validate_contact_destination(
                self.channel, self.contact_reference
            )
        return self


class ContactVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(pattern=r"^\d{6}$")


class ContactResponse(BaseModel):
    id: int
    display_name: str
    relationship_label: str | None
    channel: ContactChannel
    contact_reference: str
    is_verified: bool
    verified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ContactVerificationStartedResponse(BaseModel):
    status: Literal["SIMULATED"]
    verification_code: str
    expires_at: datetime
    message: str


class CommunicationAttemptResponse(BaseModel):
    notification_id: int
    contact_name: str | None
    channel: str
    status: Literal["SIMULATED", "PENDING", "FAILED"]
    attempted_at: datetime
    diagnostic_message: str | None
    location_included: bool
    retry_of_id: int | None
    can_retry: bool


class IncidentResponse(BaseModel):
    id: int
    reference: str
    status: str
    activation_source: str
    activated_at: datetime | None
    cancelled_at: datetime | None
    resolved_at: datetime | None
    description: str | None
    location_shared: bool
    location_included_in_simulated_notifications: bool = False
    latitude: float | None = None
    longitude: float | None = None
    notification_status: str | None
    notifications: list[NotificationResponse]
    events: list[IncidentEventResponse]
    created_at: datetime
    updated_at: datetime


class EvidenceResponse(BaseModel):
    id: int
    incident_id: int
    filename: str
    file_type: str
    file_size: int
    sha256_hash: str
    uploaded_at: datetime
    status: Literal["UNVERIFIED", "INTACT", "TAMPERED", "MISSING"]
    integrity_verified_at: datetime | None


class EvidenceVerificationResponse(BaseModel):
    evidence_id: int
    status: Literal["INTACT", "TAMPERED", "MISSING"]
    sha256_hash: str
    verified_at: datetime


class AssessmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feeling_unsafe: StrictBool = False
    thinks_followed: StrictBool = False
    unwanted_repeated_contact: StrictBool = False
    unusual_situation: StrictBool = False
    journey_changed: StrictBool = False
    gps_movement: StrictBool = False


class SignalConsidered(BaseModel):
    signal: str
    reported: bool
    used_for_classification: bool


class AssessmentResponse(BaseModel):
    id: int
    level: Literal[
        "NORMAL", "CAUTION", "ELEVATED", "USER_DECLARED_EMERGENCY"
    ]
    signals_considered: list[SignalConsidered]
    explanation: str
    recommended_action: str
    assessed_at: datetime
    method_version: str
    incident_id: int | None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    queue_owner_key: str
    full_name: str | None
    email: EmailStr
    role: Role
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse
