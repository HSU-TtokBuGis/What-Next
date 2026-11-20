package com.amp.whatnext.user.service;

import com.amp.whatnext.global.exception.BaseException;
import com.amp.whatnext.global.response.code.ErrorResponseCode;
import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.user.dto.UserResponse;
import com.amp.whatnext.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class UserService {
    private final UserRepository userRepository;

    public UserResponse getMe(AuthUser authUser) {
        return userRepository.findWithOrganizationById(authUser.userId())
                .map(UserResponse::from)
                .orElseThrow(() -> new BaseException(ErrorResponseCode.UNAUTHORIZED_REQUEST));
    }
}
