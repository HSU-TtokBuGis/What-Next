package com.amp.whatnext.performer.event;

public record HelpRequestCreatedEvent(String aiRequestId, String question, Long organizationId) {
}
