package com.amp.whatnext.expert.controller;

import com.amp.whatnext.expert.service.ExpertHelpRequestService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/expert/requests")
public class ExpertHelpRequestController {
    private final ExpertHelpRequestService expertHelpRequestService;

    @GetMapping
    public ResponseEntity<byte[]> getOpenRequests() {
        return expertHelpRequestService.getOpenRequests().toResponseEntity();
    }

    @GetMapping("/all")
    public ResponseEntity<byte[]> getAllRequests() {
        return expertHelpRequestService.getAllRequests().toResponseEntity();
    }
}
