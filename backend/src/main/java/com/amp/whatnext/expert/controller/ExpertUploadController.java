package com.amp.whatnext.expert.controller;

import com.amp.whatnext.expert.service.ExpertUploadService;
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
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.io.IOException;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/expert/uploads")
public class ExpertUploadController {
    private final ExpertUploadService expertUploadService;

    @PostMapping
    public ResponseEntity<byte[]> startUpload(@RequestBody byte[] body) {
        return expertUploadService.startUpload(body).toResponseEntity();
    }

    @GetMapping("/{uploadId}")
    public ResponseEntity<byte[]> getUploadStatus(@PathVariable("uploadId") String uploadId) {
        return expertUploadService.getUploadStatus(uploadId).toResponseEntity();
    }

    @PostMapping("/{uploadId}/complete")
    public ResponseEntity<byte[]> completeUpload(
            @AuthenticationPrincipal AuthUser authUser, @PathVariable("uploadId") String uploadId, @RequestBody byte[] body
    ) {
        return expertUploadService.completeUpload(authUser, uploadId, body).toResponseEntity();
    }

    @PostMapping("/{uploadId}/parts/{partNumber}")
    public ResponseEntity<byte[]> uploadPart(
            @PathVariable String uploadId, @PathVariable String partNumber, HttpServletRequest request
    ) throws IOException {
        String contentType = request.getContentType();
        MediaType mediaType = contentType == null
                ? MediaType.APPLICATION_OCTET_STREAM
                : MediaType.parseMediaType(contentType);
        return expertUploadService.uploadPart(
                uploadId, partNumber, mediaType, request.getContentLengthLong(), request.getInputStream()
        ).toResponseEntity();
    }
}
