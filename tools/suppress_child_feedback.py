from qgis.core import QgsProcessingFeedback

# Suppress successful child-algorithm messages to reduce console clutter.
# It works as the normal parentFeedback - it updates the progress bar, prints warnings/errors and so on,
# , but it does nothing when it receives methods such as pushInfo, pushCommandInfo, ... which gets silenced.
class SuppressChildFeedback(QgsProcessingFeedback):

	def __init__(self, parentFeedback):
		super().__init__()
		self.parentFeedback = parentFeedback

	def isCanceled(self):
		return self.parentFeedback.isCanceled()

	def setProgress(self, progress):
		self.parentFeedback.setProgress(progress)

	def reportError(self, error, fatalError=False):
		self.parentFeedback.reportError(error, fatalError)

	def pushWarning(self, warning):
		self.parentFeedback.pushWarning(warning)
