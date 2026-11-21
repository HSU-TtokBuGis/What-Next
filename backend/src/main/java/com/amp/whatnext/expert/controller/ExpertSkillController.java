package com.amp.whatnext.expert.controller;

import com.amp.whatnext.expert.service.ExpertSkillService;
import com.amp.whatnext.global.security.AuthUser;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.io.IOException;

@RestController
@RequiredArgsConstructor
public class ExpertSkillController {
    private final ExpertSkillService expertSkillService;

    @GetMapping("/api/expert/skills")
    public ResponseEntity<byte[]> getSkills(@AuthenticationPrincipal AuthUser authUser) {
        return expertSkillService.getSkills(authUser).toResponseEntity();
    }

    @GetMapping("/api/expert/jobs/{jobId}")
    public ResponseEntity<byte[]> getJob(@AuthenticationPrincipal AuthUser authUser, @PathVariable("jobId") String jobId) {
        return expertSkillService.getJob(authUser, jobId).toResponseEntity();
    }

    @PostMapping("/api/expert/jobs/{jobId}/retry")
    public ResponseEntity<byte[]> retryJob(@AuthenticationPrincipal AuthUser authUser, @PathVariable("jobId") String jobId) {
        return expertSkillService.retryJob(authUser, jobId).toResponseEntity();
    }

    @PostMapping(path = "/api/expert/videos", consumes = {"video/mp4", "video/quicktime", "video/webm"})
    public ResponseEntity<byte[]> uploadVideo(
            @AuthenticationPrincipal AuthUser authUser,
            @RequestParam("skill_id") String skillId,
            @RequestParam(value = "title", required = false) String title,
            @RequestParam(value = "equipment", required = false) String equipment,
            HttpServletRequest request
    ) throws IOException {
        return expertSkillService.uploadVideo(
                authUser, skillId, title, equipment, MediaType.parseMediaType(request.getContentType()),
                request.getContentLengthLong(), request.getInputStream()
        ).toResponseEntity();
    }

    @GetMapping("/api/expert/skills/{id}/review")
    public ResponseEntity<byte[]> getReview(
            @AuthenticationPrincipal AuthUser authUser, @PathVariable("id") String skillId
    ) {
        return expertSkillService.getReview(authUser, skillId).toResponseEntity();
    }

    @PostMapping("/api/expert/skills/{id}/edits")
    public ResponseEntity<byte[]> editDraft(
            @AuthenticationPrincipal AuthUser authUser, @PathVariable("id") String skillId, @RequestBody byte[] body
    ) {
        return expertSkillService.editDraft(authUser, skillId, body).toResponseEntity();
    }

    @PostMapping("/api/expert/skills/{id}/approve")
    public ResponseEntity<byte[]> approveDraft(
            @AuthenticationPrincipal AuthUser authUser, @PathVariable("id") String skillId, @RequestBody byte[] body
    ) {
        return expertSkillService.approveDraft(authUser, skillId, body).toResponseEntity();
    }
}
