package com.amp.whatnext.auth.dto;

import com.amp.whatnext.user.dto.UserResponse;

public record AuthResponse(String token, UserResponse user) {
}
