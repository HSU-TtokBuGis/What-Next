package com.amp.whatnext.expert.controller;

import com.amp.whatnext.expert.dto.ExpertWorkResponse;
import com.amp.whatnext.expert.service.ExpertWorkService;
import com.amp.whatnext.global.security.AuthUser;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequiredArgsConstructor
public class ExpertWorkController {
    private final ExpertWorkService expertWorkService;

    @GetMapping("/api/expert/works")
    public List<ExpertWorkResponse> getMyWorks(@AuthenticationPrincipal AuthUser authUser) {
        return expertWorkService.getMyWorks(authUser.userId());
    }
}
