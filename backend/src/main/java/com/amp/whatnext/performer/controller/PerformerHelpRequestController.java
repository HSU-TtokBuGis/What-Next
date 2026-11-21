package com.amp.whatnext.performer.controller;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.performer.dto.HelpRequestResponse;
import com.amp.whatnext.performer.service.PerformerHelpRequestService;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/performer/requests")
public class PerformerHelpRequestController {
    private final PerformerHelpRequestService performerHelpRequestService;

    @GetMapping
    public List<HelpRequestResponse> getMyHelpRequests(@AuthenticationPrincipal AuthUser authUser) {
        return performerHelpRequestService.getMyHelpRequests(authUser);
    }

    @GetMapping("/{requestId}")
    public HelpRequestResponse getMyHelpRequest(
            @AuthenticationPrincipal AuthUser authUser, @PathVariable String requestId) {
        return performerHelpRequestService.getMyHelpRequest(authUser, requestId);
    }
}
