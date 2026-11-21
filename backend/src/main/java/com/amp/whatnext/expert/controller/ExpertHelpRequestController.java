package com.amp.whatnext.expert.controller;

import com.amp.whatnext.expert.service.ExpertHelpRequestService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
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

    @PostMapping("/{rid}/answer")
    public ResponseEntity<byte[]> answerRequest(@PathVariable("rid") String requestId, @RequestBody byte[] body) {
        return expertHelpRequestService.answerRequest(requestId, body).toResponseEntity();
    }
}
