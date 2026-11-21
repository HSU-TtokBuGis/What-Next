package com.amp.whatnext.notification.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record PushTokenRequest(@NotBlank @Size(max = 255) String token) {
}
