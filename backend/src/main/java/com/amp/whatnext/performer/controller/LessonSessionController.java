package com.amp.whatnext.performer.controller;

import com.amp.whatnext.global.security.AuthUser;
import com.amp.whatnext.performer.service.LessonSessionService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/sessions")
public class LessonSessionController {
    private final LessonSessionService lessonSessionService;

    @PostMapping
    public ResponseEntity<byte[]> start(@AuthenticationPrincipal AuthUser authUser, @RequestBody byte[] body) {
        return lessonSessionService.start(authUser, body).toResponseEntity();
    }

    @GetMapping("/{sessionId}")
    public ResponseEntity<byte[]> getView(@PathVariable String sessionId) {
        return lessonSessionService.getView(sessionId).toResponseEntity();
    }

    @PostMapping("/{sessionId}/next")
    public ResponseEntity<byte[]> next(@PathVariable String sessionId) {
        return lessonSessionService.next(sessionId).toResponseEntity();
    }

    @PostMapping("/{sessionId}/previous")
    public ResponseEntity<byte[]> previous(@PathVariable String sessionId) {
        return lessonSessionService.previous(sessionId).toResponseEntity();
    }

    @PostMapping("/{sessionId}/baseline")
    public ResponseEntity<byte[]> baseline(@PathVariable String sessionId, @RequestBody byte[] body) {
        return lessonSessionService.baseline(sessionId, body).toResponseEntity();
    }

    @PostMapping("/{sessionId}/check")
    public ResponseEntity<byte[]> check(@PathVariable String sessionId, @RequestBody byte[] body) {
        return lessonSessionService.check(sessionId, body).toResponseEntity();
    }

    @PostMapping("/{sessionId}/locate")
    public ResponseEntity<byte[]> locate(@PathVariable String sessionId, @RequestBody byte[] body) {
        return lessonSessionService.locate(sessionId, body).toResponseEntity();
    }

    @PostMapping("/{sessionId}/manual_confirm")
    public ResponseEntity<byte[]> manualConfirm(
            @PathVariable String sessionId, @RequestBody(required = false) byte[] body) {
        return lessonSessionService.manualConfirm(sessionId, body).toResponseEntity();
    }

    @PostMapping("/{sessionId}/events")
    public ResponseEntity<byte[]> recordEvent(@PathVariable String sessionId, @RequestBody byte[] body) {
        return lessonSessionService.recordEvent(sessionId, body).toResponseEntity();
    }

    @PostMapping("/{sessionId}/ask")
    public ResponseEntity<byte[]> ask(
            @AuthenticationPrincipal AuthUser authUser, @PathVariable String sessionId, @RequestBody byte[] body) {
        return lessonSessionService.ask(authUser, sessionId, body).toResponseEntity();
    }

    @PostMapping("/{sessionId}/escalate")
    public ResponseEntity<byte[]> escalate(
            @AuthenticationPrincipal AuthUser authUser, @PathVariable String sessionId, @RequestBody byte[] body) {
        return lessonSessionService.escalate(authUser, sessionId, body).toResponseEntity();
    }

    @GetMapping("/{sessionId}/answers")
    public ResponseEntity<byte[]> getAnswers(@PathVariable String sessionId) {
        return lessonSessionService.getAnswers(sessionId).toResponseEntity();
    }
}
